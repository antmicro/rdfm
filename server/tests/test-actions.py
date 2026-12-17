import pytest
import time
import json
import requests
from mocks.device import MockedDevice
import httpx
import simple_websocket
import threading
import base64
from common import gettimeout
from sqlalchemy import text

SERVER = "http://127.0.0.1:5000/"
DEVICE_ACTIONS_ENDPOINT = f"{SERVER}/api/v2/devices/00:00:00:00:00:00/action/list"
DEVICE_ACTIONS_VALID_EXEC_ENDPOINT = f"{SERVER}/api/v2/devices/00:00:00:00:00:00/action/exec/valid"
DEVICE_ACTIONS_INVALID_EXEC_ENDPOINT = f"{SERVER}/api/v2/devices/00:00:00:00:00:00/action/exec/invalid"
DEVICE_ACTIONS_UNSUPPORTED_EXEC_ENDPOINT = f"{SERVER}/api/v2/devices/00:00:00:00:00:00/action/exec/unsupported"
DEVICE_ACTION_LOG_ENDPOINT = f"{SERVER}/api/v2/devices/00:00:00:00:00:00/action/log"
DEVICE_PENDING_ACTIONS_ENDPOINT = f"{SERVER}/api/v2/devices/00:00:00:00:00:00/action/pending"
DEVICE_REMOVE_ACTIONS_ENDPOINT = f"{SERVER}/api/v2/devices/00:00:00:00:00:00/action/remove"
DOWNLOAD_URL_PREFIX = f"{SERVER}local_storage_multipart/multipart/rdfm.actions"

WAIT_FOR_DEVICE_TIMEOUT = gettimeout(30)
WAIT_FOR_ALL_ACTIONS_TIMEOUT = gettimeout(30)

ACTIONS = [
    {
        "action_id": "valid",
        "action_name": "Valid action",
        "description": "Description of echo action",
        "command": ["echo", "Executing echo action"],
        "timeout": 1.0
    },
    {
        "action_id": "invalid",
        "action_name": "Invalid action",
        "description": "This action will fail",
        "command": ["echo", "Executing echo action"],
        "timeout": 1.0
    }
]

GENERATED_FILE_NAME = "produced_file"
GENERATED_FILE_CONTENT = b"hello world"

def client_ws(dev):
    ws = simple_websocket.Client.connect(f"{SERVER}/api/v1/devices/ws", headers={"Authorization": f"Bearer token={dev.token}"})
    ws.send(json.dumps({
        "method": "capability_report",
        "capabilities": {
            "action": True
        }
    }))

    while True:
        try:
            data = ws.receive()
        except:
            return
        data = json.loads(data)
        match data["method"]:
            case "action_list_query":
                resp = {
                    "method": "action_list_update",
                    "actions": ACTIONS,
                }
                ws.send(json.dumps(resp))
            case "action_exec":
                control = {
                    "method": "action_exec_control",
                    "status": "ok",
                    "execution_id": data["execution_id"],
                }
                ws.send(json.dumps(control))
                if data["action_id"] == "valid":
                    generated_file = {
                        "method": "action_exec_generated_file",
                        "execution_id": data["execution_id"],
                        "filename": GENERATED_FILE_NAME,
                        "content": base64.b64encode(GENERATED_FILE_CONTENT).decode(),
                    }
                    ws.send(json.dumps(generated_file))
                # Result must be sent after generated files
                result = {
                    "method": "action_exec_result",
                    "status_code": 0 if data["action_id"] == "valid" else -1,
                    "output": "echo" if data["action_id"] == "valid" else "",
                    "execution_id": data["execution_id"],
                }
                ws.send(json.dumps(result))
            case _:
                ws.send(json.dumps({}))


async def client(dev):
    dev.auth()
    async with httpx.AsyncClient(timeout=None) as session:
        await dev.register(session)
    dev.auth()

    t = threading.Thread(target=client_ws, args=(dev, ))
    t.start()


def wait_for_device_connection(timeout = WAIT_FOR_DEVICE_TIMEOUT):
    start = time.time()

    while time.time() - start < timeout:
        resp = requests.get(DEVICE_ACTIONS_ENDPOINT)
        if resp.status_code == 200:
            return True
        time.sleep(0.1)
    return False


def wait_for_action_execution(timeout = WAIT_FOR_ALL_ACTIONS_TIMEOUT):
    start = time.time()

    # Wait until actions are executed
    while time.time() - start < timeout:
        time.sleep(1)
        resp = requests.get(DEVICE_ACTION_LOG_ENDPOINT)
        assert resp.status_code == 200
        actions = resp.json()
        status_codes = [action["status"] for action in actions]
        if ("pending" in status_codes or "sent" in status_codes):
            continue

        return actions

    pytest.fail("Timed out waiting for all actions to be executed")


@pytest.mark.asyncio
async def test_actions(setup_server, alembic_engine):
    # Request action before device connects
    resp = requests.get(DEVICE_ACTIONS_VALID_EXEC_ENDPOINT)
    assert resp.status_code == 202

    # Check if action appears in action log
    resp = requests.get(DEVICE_ACTION_LOG_ENDPOINT)
    assert resp.status_code == 200
    actions = resp.json()
    assert actions[0]["action"] == "valid"
    assert actions[0]["status"] == "pending"

    # Clear action log
    resp = requests.delete(DEVICE_ACTION_LOG_ENDPOINT)
    assert resp.status_code == 200

    # Check if action is still in the log after clearing
    resp = requests.get(DEVICE_ACTION_LOG_ENDPOINT)
    assert resp.status_code == 200
    actions = resp.json()
    assert actions[0]["action"] == "valid"
    assert actions[0]["status"] == "pending"

    # Connect device
    dev = MockedDevice("00:00:00:00:00:00", "v0", "dummy")
    await client(dev)
    connected = wait_for_device_connection()
    assert connected == True

    # Request action list
    resp = requests.get(DEVICE_ACTIONS_ENDPOINT)
    assert resp.status_code == 200
    actions = resp.json()
    assert actions == ACTIONS

    # Execute valid action
    resp = requests.get(DEVICE_ACTIONS_VALID_EXEC_ENDPOINT)
    assert resp.status_code == 200
    result = resp.json()
    assert result["output"] == "echo"
    assert result["status_code"] == 0

    # Execute invalid action
    resp = requests.get(DEVICE_ACTIONS_INVALID_EXEC_ENDPOINT)
    assert resp.status_code == 200
    result = resp.json()
    assert result["output"] == ""
    assert result["status_code"] == -1

    # Check if all actions appear in action log
    actions = wait_for_action_execution()
    assert actions[0]["action"] == "invalid"
    assert actions[0]["status"] == "-1"
    assert actions[0]["download_url"] == None
    assert actions[1]["action"] == "valid"
    assert actions[1]["status"] == "0"
    assert actions[1]["download_url"].startswith(DOWNLOAD_URL_PREFIX)
    assert len(actions[1]["generated_files"]) == 1
    generated_file = actions[1]["generated_files"][0]
    assert generated_file["exec_id"] == actions[1]["id"]
    assert generated_file["filename"] == GENERATED_FILE_NAME
    assert generated_file["download_url"].startswith(DOWNLOAD_URL_PREFIX)
    assert actions[2]["action"] == "valid"
    assert actions[2]["status"] == "0"
    assert actions[2]["download_url"].startswith(DOWNLOAD_URL_PREFIX)
    assert len(actions[2]["generated_files"]) == 1
    generated_file = actions[2]["generated_files"][0]
    assert generated_file["exec_id"] == actions[2]["id"]
    assert generated_file["filename"] == GENERATED_FILE_NAME
    assert generated_file["download_url"].startswith(DOWNLOAD_URL_PREFIX)

    # The database must store storage object keys, not presigned URLs,
    # so that download links can be regenerated on request
    with alembic_engine.connect() as conn:
        keys = dict(conn.execute(text(
            "SELECT id, download_key FROM action_logs")).fetchall())
        generated_keys = [row[0] for row in conn.execute(text(
            "SELECT download_key FROM generated_files")).fetchall()]

    for action in actions:
        key = keys[action["id"]]
        if action["download_url"] is None:
            assert key is None
        else:
            assert key.startswith("rdfm.actions/")
            assert "://" not in key

    assert generated_keys, "generated files should be stored"
    for key in generated_keys:
        assert key.startswith("rdfm.actions/")
        assert "://" not in key

    # Clear action log
    resp = requests.delete(DEVICE_ACTION_LOG_ENDPOINT)
    assert resp.status_code == 200

    # Check if action log is empty
    action_log = requests.get(DEVICE_ACTION_LOG_ENDPOINT)
    assert action_log.status_code == 200
    assert action_log.content == b"[]\n"


@pytest.mark.asyncio
async def test_removing_pending_actions(setup_server):
    # Request actions
    resp = requests.get(DEVICE_ACTIONS_VALID_EXEC_ENDPOINT)
    assert resp.status_code == 202
    resp = requests.get(DEVICE_ACTIONS_VALID_EXEC_ENDPOINT)
    assert resp.status_code == 202
    resp = requests.get(DEVICE_ACTIONS_VALID_EXEC_ENDPOINT)
    assert resp.status_code == 202

    # Check if actions appears in action log
    resp = requests.get(DEVICE_ACTION_LOG_ENDPOINT)
    assert resp.status_code == 200
    actions = resp.json()
    assert actions[0]["action"] == "valid"
    assert actions[0]["status"] == "pending"
    assert actions[1]["action"] == "valid"
    assert actions[1]["status"] == "pending"
    assert actions[2]["action"] == "valid"
    assert actions[2]["status"] == "pending"
    assert len(actions) == 3

    # Remove pending actions
    resp = requests.delete(DEVICE_PENDING_ACTIONS_ENDPOINT)
    assert resp.status_code == 200

    # Check if action log is empty
    action_log = requests.get(DEVICE_ACTION_LOG_ENDPOINT)
    assert action_log.status_code == 200
    assert action_log.content == b"[]\n"


@pytest.mark.asyncio
async def test_removing_selected_actions(setup_server):
    # Request actions
    resp = requests.get(DEVICE_ACTIONS_VALID_EXEC_ENDPOINT)
    assert resp.status_code == 202
    resp = requests.get(DEVICE_ACTIONS_VALID_EXEC_ENDPOINT)
    assert resp.status_code == 202
    resp = requests.get(DEVICE_ACTIONS_VALID_EXEC_ENDPOINT)
    assert resp.status_code == 202

    # Check if action appears in action log
    resp = requests.get(DEVICE_ACTION_LOG_ENDPOINT)
    assert resp.status_code == 200
    actions = resp.json()
    assert actions[0]["action"] == "valid"
    assert actions[0]["status"] == "pending"
    assert actions[1]["action"] == "valid"
    assert actions[1]["status"] == "pending"
    assert actions[2]["action"] == "valid"
    assert actions[2]["status"] == "pending"
    assert len(actions) == 3

    id0 = actions[0]["id"]
    id1 = actions[1]["id"]
    id2 = actions[2]["id"]
    ids = {
        "actions": [id0, id2]
    }

    # Remove two actions
    resp = requests.post(DEVICE_REMOVE_ACTIONS_ENDPOINT, json=ids)
    assert resp.status_code == 200

    # Check action log content
    resp = requests.get(DEVICE_ACTION_LOG_ENDPOINT)
    assert resp.status_code == 200
    actions = resp.json()
    assert actions[0]["id"] == id1
    assert actions[0]["action"] == "valid"
    assert actions[0]["status"] == "pending"
    assert len(actions) == 1


@pytest.mark.asyncio
async def test_unsupported_actions(setup_server):
    # Request action before device connects
    resp = requests.get(DEVICE_ACTIONS_VALID_EXEC_ENDPOINT)
    assert resp.status_code == 202

    # Request unsupported action before device connects
    resp = requests.get(DEVICE_ACTIONS_UNSUPPORTED_EXEC_ENDPOINT)
    assert resp.status_code == 202

    # Check action log
    resp = requests.get(DEVICE_ACTION_LOG_ENDPOINT)
    assert resp.status_code == 200
    actions = resp.json()
    assert actions[0]["action"] == "unsupported"
    assert actions[0]["status"] == "pending"
    assert actions[1]["action"] == "valid"
    assert actions[1]["status"] == "pending"

    # Connect device
    dev = MockedDevice("00:00:00:00:00:00", "v0", "dummy")
    await client(dev)
    connected = wait_for_device_connection()
    assert connected == True

    actions = wait_for_action_execution()

    assert actions[0]["action"] == "unsupported"
    assert actions[0]["status"] == "error"
    assert actions[1]["action"] == "valid"
    assert actions[1]["status"] == "0"
