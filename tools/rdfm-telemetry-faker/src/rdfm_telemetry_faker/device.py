"""Talking to the RDFM management server as a device.

Mirrors what the RDFM Linux client does: authenticate with a signed
request to /api/v1/auth/device, then lease a Kafka topic with
/api/v1/pubsub/request_topic.
"""

import json
import logging
import time
from base64 import b64encode
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

log = logging.getLogger(__name__)

DEVICE_SIGNATURE_HEADER = "X-RDFM-Device-Signature"
# Re-authenticate this many seconds before the token expires
TOKEN_EXPIRY_MARGIN_S = 30


@dataclass
class TopicLease:
    bootstrap_servers: str
    topic: str


class DeviceUnauthorized(Exception):
    """The server does not (yet) accept this device."""


def load_or_create_key(path: Path) -> rsa.RSAPrivateKey:
    """Load the device's RSA key, generating it on first use.

    The key has to persist between runs: the server identifies a device by
    its MAC address *and* public key, so a new key means a new approval.
    """
    if path.exists():
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            raise ValueError(f"{path} does not contain an RSA private key")
        return key

    log.info("Generating a new RSA key in %s", path)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    path.chmod(0o600)
    return key


class FakeDevice:
    def __init__(
        self,
        server_url: str,
        mac: str,
        key: rsa.RSAPrivateKey,
        devtype: str,
        sw_version: str,
        cacert: Optional[str] = None,
    ):
        self.server_url = server_url.rstrip("/")
        self.mac = mac
        self.key = key
        self.devtype = devtype
        self.sw_version = sw_version
        # `verify` for requests: CA bundle path, or default system CAs
        self.verify: str | bool = cacert if cacert else True

        self.token: Optional[str] = None
        self._token_deadline = 0.0

    @property
    def public_key_pem(self) -> str:
        return (
            self.key.public_key()
            .public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode()
        )

    def _sign(self, body: bytes) -> str:
        signature = self.key.sign(body, padding.PKCS1v15(), hashes.SHA256())
        return b64encode(signature).decode()

    def authenticate(self) -> str:
        """Fetch a fresh device token.

        Raises:
            DeviceUnauthorized: the device is awaiting approval on the server.
        """
        body = json.dumps(
            {
                "metadata": {
                    "rdfm.software.version": self.sw_version,
                    "rdfm.hardware.devtype": self.devtype,
                    "rdfm.hardware.macaddr": self.mac,
                },
                "public_key": self.public_key_pem,
                "timestamp": int(time.time()),
            }
        ).encode()
        # The signature covers the exact request body bytes
        resp = requests.post(
            f"{self.server_url}/api/v1/auth/device",
            data=body,
            headers={
                "Content-Type": "application/json",
                DEVICE_SIGNATURE_HEADER: self._sign(body),
            },
            verify=self.verify,
            timeout=10,
        )
        if resp.status_code == 401:
            raise DeviceUnauthorized()
        resp.raise_for_status()

        payload = resp.json()
        self.token = payload["token"]
        self._token_deadline = time.monotonic() + payload["expires"] - TOKEN_EXPIRY_MARGIN_S
        log.info("Authenticated, token valid for %ss", payload["expires"])
        return self.token

    def wait_for_approval(self, retry_interval: float) -> None:
        """Authenticate, retrying until an administrator approves the device."""
        announced = False
        while True:
            try:
                self.authenticate()
                return
            except DeviceUnauthorized:
                if not announced:
                    log.warning(
                        "Device %s is not authorized yet. Approve it in the webui "
                        "or with `rdfm-mgmt devices auth %s`. Retrying every %ss...",
                        self.mac,
                        self.mac,
                        retry_interval,
                    )
                    announced = True
                time.sleep(retry_interval)

    def token_expiring(self) -> bool:
        return self.token is None or time.monotonic() >= self._token_deadline

    def request_topic(self) -> TopicLease:
        if self.token_expiring():
            self.authenticate()
        resp = requests.post(
            f"{self.server_url}/api/v1/pubsub/request_topic",
            headers={"Authorization": f"Bearer token={self.token}"},
            verify=self.verify,
            timeout=30,
        )
        resp.raise_for_status()
        payload = resp.json()
        lease = TopicLease(payload["bootstrap_servers"], payload["topic"])
        log.info("Leased topic %s on %s", lease.topic, lease.bootstrap_servers)
        return lease
