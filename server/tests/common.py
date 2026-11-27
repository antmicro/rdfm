import os
import time
import re
import requests
import jwt
import urllib.parse
import base64
import json
from dataclasses import dataclass, field
from typing import Any, Optional
from Crypto.PublicKey import RSA
from Crypto.Hash import SHA256
from Crypto.Signature.pkcs1_15 import PKCS115_SigScheme
from kafka import KafkaProducer
from kafka.errors import NoBrokersAvailable
from pathlib import Path

def gettimeout(timeout: int | float) -> int | float:
    """ Return a wrapped timeout value to be used for tests.

    This should be used to wrap any timeout value used by tests. When executed
    in CI, all timeouts are multiplied either by 3, or by the multiplier
    specified in envvar RDFM_CI_TIMEOUT_MULTIPLIER.
    """
    if "CI" in os.environ:
        mult = os.environ.get("RDFM_CI_TIMEOUT_MULTIPLIER", 3)
        return timeout * int(mult)
    else:
        return timeout


# Which path to use for probing by default
PROBE_PATH_DEFAULT = "/api/v1/packages"
# Which status code should be considered a successful response
PROBE_SUCCESS_STATUS = 200
# Path to the DB file to use for tests
DBPATH = "test-db.db"
# Server URL
HOSTNAME = "127.0.0.1"
PORT = 5000
SERVER = f"http://{HOSTNAME}:{PORT}/"
SERVER_WS = f"ws://{HOSTNAME}:{PORT}/"
# Default place to store local packages
LOCAL_PACKAGE_DIR = "/tmp/.rdfm-local-storage"
# Server wait timeout, in seconds
SERVER_WAIT_TIMEOUT = gettimeout(120)
KAFKA_BROKER_WAIT_INTERVAL = 1
# Shared JWT secret for test purposes. We rely on this to sythesize fake JWT
# tokens for testing endpoints without hitting the server auth.
TEST_JWT_SECRET = "RDFM_DEV_JWT_81fc94f99507481390b944688493afbc8fa165ec227c34127c45bb5a1d31149c"

KAFKA_CLUSTER_ID = "foobarbaz"
KAFKA_CONFIG_REL_PATH = Path("server.properties")
KAFKA_DEVICE = "00:00:00:00:00:00"
KAFKA_TOPIC = "00-00-00-00-00-00"
KAFKA_SINGULARITY_IMAGE = "test_kafka.sif"

# Commonly used endpoints
AUTH_ENDPOINT = f"{SERVER}/api/v1/auth"
GROUPS_ENDPOINT = f"{SERVER}/api/v2/groups"
PACKAGES_ENDPOINT = f"{SERVER}/api/v1/packages"
UPDATES_ENDPOINT = f"{SERVER}/api/v1/update/check"
DEVICES_ENDPOINT = f"{SERVER}/api/v2/devices"
LOGS_ENDPOINT = f"{SERVER}/api/v1/logs"
PUBSUB_ENDPOINT = f"{SERVER}/api/v1/pubsub"
DEVICES_WS = f"{SERVER}/api/v1/devices/ws"


@dataclass
class ProcessConfig():
    """A class representing RDFM server configuration
    """
    insert_mocks: bool = True
    no_ssl: bool = True
    no_api_auth: bool = True
    debug: bool = True
    enable_pubsub: bool = False
    no_new_auth_requests: bool = False
    # Environment variables to set when starting the server process.
    env: dict[str, str] = field(default_factory=lambda: {})

    # external-docker specific
    docker_env_file: Optional[str] = None
    docker_compose_file: str = "deploy/docker-compose.development.yml"


def make_signature(key_pair, payload_bytes):
    """ Generates the signature that will be placed in the signature header
    """
    h = SHA256.new(payload_bytes)
    s = PKCS115_SigScheme(key_pair)
    signature = s.sign(h)
    return base64.b64encode(signature)


def make_authentication_request(metadata, key_pair):
    """ Creates the authentication request structure
    """
    return {
        "metadata": metadata,
        "public_key": key_pair.public_key().export_key("PEM").decode("utf-8"),
        "timestamp": int(time.time())
    }


class SimpleDevice():
    """ Device metadata """
    metadata: dict[str, str]
    """ The device's private/public key pair """
    key_pair: RSA.RsaKey
    """ Authentication request as dictionary """
    request: dict[str, Any]
    """ Authentication request as raw bytes """
    request_bytes: bytes
    """ Base64 signature to put in the request"""
    signature: str


    def __init__(self, metadata, key: Optional[RSA.RsaKey] = None) -> None:
        self.metadata = metadata
        if key is None:
            self.key_pair = RSA.generate(bits=2048)
        else:
            self.key_pair = key
        self.request = make_authentication_request(self.metadata, self.key_pair)
        # The signature must be calculated on the raw bytes
        # No further modification of `payload` allowed!
        self.request_bytes = json.dumps(self.request).encode("utf-8")
        self.signature = make_signature(self.key_pair, self.request_bytes)


def manager_shell_ws(mac: str):
    return f"{SERVER_WS}/api/v1/devices/{mac}/shell"


def device_attach_shell_ws(mac: str, session: str):
    return f"{manager_shell_ws(mac)}/attach/{session}"


def wait_for_api(timeout: int,
                 server_url: str,
                 probe_path: str = PROBE_PATH_DEFAULT,
                 success_status: int = PROBE_SUCCESS_STATUS) -> bool:
    """ Wait for the API to become accessible by probing one of
        the endpoints until the specified status code is returned.

    Args:
        timeout: how long to wait for, in seconds
        server_url: base URL of the server

    Returns:
        True, if the API has become accessible
        False, if a timeout occurred
    """
    if timeout <= 0:
        raise ValueError("timeout should be greater than zero")

    probe_path = "/api/v1/packages"
    probe_url = urllib.parse.urljoin(server_url, probe_path)

    time_left = timeout
    last = time.time()
    while time_left > 0:
        now = time.time()
        time_left -= now - last
        last = now
        try:
            resp = requests.get(probe_url)
            if resp.status_code == success_status:
                return True
            time.sleep(0.1)
        except:
            time.sleep(0.1)
    return False


def create_fake_device_token():
    """ Creates a fake device token to use for mocking device authentication
        during API tests
    """
    from auth.device import DeviceToken
    from auth import JWT_ALGO
    token = DeviceToken()
    token.created_at = int(time.time())
    token.expires = 600
    token.device_id = "00:00:00:00:00:00"
    return jwt.encode(token.to_dict(), TEST_JWT_SECRET, algorithm=JWT_ALGO)

def device_fetch_all() -> list[dict]:
    """ Fetches all authorized devices.
    """
    response = requests.get(DEVICES_ENDPOINT)
    assert response.status_code == 200, "fetching devices should succeed"
    return response.json()


def package_create_dummy(meta: dict[str, str], size: int = 1024):
    """ Create a package with the specified metadata and dummy content.
    """
    dummy_package = {
        "file": ("file", b"\xff" * size)
    }
    for k, v in meta.items():
        dummy_package[k] = (None, v)
    response = requests.post(PACKAGES_ENDPOINT, files=dummy_package)
    assert response.status_code == 200, "making a test package should succeed"
    return response

def package_fetch_all() -> list[dict]:
    """ Fetches all packages.
    """
    response = requests.get(PACKAGES_ENDPOINT)
    assert response.status_code == 200, "fetching package should succeed"
    return response.json()

def package_delete(pid: int):
    """ Deletes package with `pid`.
    """
    response = requests.delete(f"{PACKAGES_ENDPOINT}/{pid}")
    assert response.status_code == 200, "deleting package should succeed"


def group_create(**metadata) -> dict:
    """ Creates new group with `metadata`.
    """
    json_default_priority = {}
    json_default_priority["metadata"] = metadata

    response = requests.post(GROUPS_ENDPOINT, json=json_default_priority)
    assert response.status_code == 200, "creating group should succeed"
    return response.json()

def group_assign_packages(gid: int, ids: list[int]):
    """ Assign the packages from `ids` to group `gid`.
    """
    response = requests.post(f"{GROUPS_ENDPOINT}/{gid}/package", json={
        "packages": ids
    })
    assert response.status_code == 200, "assigning packages should succeed"

def group_assign_devices(gid: int, add: list[int] = None, remove: list[int] = None):
    """ Adds or removes devices from group `gid`.
    """
    response = requests.patch(f"{GROUPS_ENDPOINT}/{gid}/devices", json={
        "add": add if add else [],
        "remove": remove if remove else [],
    })
    assert response.status_code == 200, "assigning devices should succeed"

def group_delete(gid: int):
    """ Deletes group `gid`.
    """
    response = requests.delete(f"{GROUPS_ENDPOINT}/{gid}")
    assert response.status_code == 200, "deleting group should succeed"

def update_check(meta: dict[str, str]) -> Optional[int]:
    """ Simulate an update check of a device with metadata `meta`.
    """
    response = requests.post(UPDATES_ENDPOINT, json=meta, headers={
        "Authorization": f"Bearer token={create_fake_device_token()}",
    })
    assert response.status_code in [200, 204], "update check should return a successful status code"
    match response.status_code:
        case 200:
            return response.json()["id"]
        case 204:
            return None


def group_change_policy(gid: int, policy: str):
    """ Change a group's update policy.
    """
    response = requests.post(f"{GROUPS_ENDPOINT}/{gid}/policy", json={
        "policy": policy
    })
    assert response.status_code == 200, "changing policy should succeed"

def auth_pending() -> list[dict]:
    """ Returns all pending devices.
    """
    response = requests.get(f"{AUTH_ENDPOINT}/pending")
    assert response.status_code == 200, "changing policy should succeed"
    return response.json()


def wait_for_broker(broker: str,
                    timeout: int = SERVER_WAIT_TIMEOUT,
                    interval: int = KAFKA_BROKER_WAIT_INTERVAL) -> bool:
    start = time.time()
    while True:
        try:
            producer = KafkaProducer(bootstrap_servers=broker)
            producer.close()
            return True
        except NoBrokersAvailable:
            if time.time() - start > timeout:
                return False
            print("Broker not available, waiting...")
            time.sleep(interval)


def find_endpoint_in_cfg(listener: str, cwd: Path, kafka_config_rel_path: Path) -> str:
    with open(cwd / kafka_config_rel_path) as f:
        pattern = f"{re.escape(listener)}:\\/\\/([A-Za-z0-9\\.]+:[0-9]+)"
        match = re.search(pattern, f.read())
        assert match is not None, f"searching {kafka_config_rel_path} must yield a result"
        assert match.groups()[0], f"searching {kafka_config_rel_path} must yield a result"
        return match.groups()[0]
