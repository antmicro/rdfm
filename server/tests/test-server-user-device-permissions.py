"""Device permission checks on routes identifying the device by its ID or
its MAC address (api.v1.middleware.check_device_permission).

Uses the pubsub routes, which identify devices both ways. Only paths decided
before contacting Kafka are exercised, so no broker is needed.
"""
import os
import subprocess

import pytest
import requests

from common import SERVER_WAIT_TIMEOUT, wait_for_api
from mocks.oauth2_token_introspection import (  # noqa: F401
    start_token_mock,
    configure_token_mock,
    MockConfig,
)

SERVER = "http://127.0.0.1:5000/"
AUTH_AS_USER = {
    "Authorization": "Bearer token=user"
}


@pytest.fixture()
def process(db, configure_token_mock, request):
    """Server with the Kafka integration routes registered (pubsub).

    The broker addresses are not reachable, tests using this fixture must only
    exercise paths that are decided before contacting Kafka.
    """
    new_env = os.environ.copy()
    new_env["JWT_SECRET"] = "TESTDEVELOPMENTSECRET123"
    new_env["RDFM_OAUTH_URL"] = configure_token_mock
    new_env["RDFM_OAUTH_CLIENT_ID"] = "rdfm-server-introspection"
    new_env["RDFM_OAUTH_CLIENT_SEC"] = "qPsZzvAUtDVREjJyuyAEu3SDBQElATgX"
    new_env["RDFM_DEV_BOOTSTRAP_SERVERS"] = "127.0.0.1:1"
    new_env["RDFM_MGMT_BOOTSTRAP_SERVERS"] = "127.0.0.1:1"
    new_env["RDFM_PUBSUB_MGMT_AUTH_URL"] = "http://127.0.0.1:1/token"
    new_env["RDFM_PUBSUB_MGMT_OAUTH_AUDIENCE"] = "unused"

    print("Starting server..")
    process = subprocess.Popen([
        "poetry", "run", "python3", "-m", "rdfm_mgmt_server",
        "--debug", "--no-ssl", "--test-mocks", "--enable-pubsub",
        "--database", request.getfixturevalue(db)
    ], env=new_env)
    assert wait_for_api(SERVER_WAIT_TIMEOUT, SERVER, success_status=401), "server has started successfully"

    yield process

    print("Shutting down server..")
    process.kill()


@pytest.mark.parametrize('token_mock_config', [MockConfig(valid=True)])
def test_device_permission_by_identifier(process):
    """ Device permission checks on routes identifying the device by its ID
        (rather than its MAC address) deny access instead of failing.
    """
    pubsub = f"{SERVER}/api/v1/pubsub/device"

    resp = requests.get(f"{pubsub}/1", headers=AUTH_AS_USER)
    assert resp.status_code == 404, "reading a device without permission should be denied"

    resp = requests.delete(f"{pubsub}/1", headers=AUTH_AS_USER)
    assert resp.status_code == 403, "modifying a device without permission should be denied"

    resp = requests.get(f"{pubsub}/1000", headers=AUTH_AS_USER)
    assert resp.status_code == 404, "an unknown device should look like a forbidden one"

    resp = requests.delete(f"{pubsub}/1000", headers=AUTH_AS_USER)
    assert resp.status_code == 403, "an unknown device should look like a forbidden one"

    # The same through a route identifying the device by its MAC address
    resp = requests.get(f"{pubsub}/00:00:00:00:00:00/records", headers=AUTH_AS_USER)
    assert resp.status_code == 404, "reading a device without permission should be denied"

    resp = requests.get(f"{pubsub}/ff:ff:ff:ff:ff:ff/records", headers=AUTH_AS_USER)
    assert resp.status_code == 404, "an unknown device should look like a forbidden one"
