"""Tests for reading device telemetry from Kafka (device_mgmt.telemetry).

The integration tests require a plaintext Kafka broker, given with
RDFM_TEST_KAFKA_BOOTSTRAP (e.g. `localhost:9094` from
server/deploy/telemetry-dev). They are skipped when it is not set.
"""
import os
import time
import uuid

import pytest
from flask import Flask
from kafka import KafkaProducer
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.consumer.fetcher import ConsumerRecord

import configuration
from device_mgmt.protos.log_pb2 import log as LogMessage
from device_mgmt.telemetry import (
    InvalidCursor,
    decode_record,
    fetch_device_records,
    format_cursor,
    parse_cursor,
)

KAFKA_BOOTSTRAP = os.environ.get("RDFM_TEST_KAFKA_BOOTSTRAP")
requires_kafka = pytest.mark.skipif(KAFKA_BOOTSTRAP is None,
                                    reason="RDFM_TEST_KAFKA_BOOTSTRAP not set")


def make_value(entry: str, device_time_ms: int) -> bytes:
    msg = LogMessage(entry=entry)
    msg.device_time.FromMilliseconds(device_time_ms)
    return msg.SerializeToString()


def make_record(key, value, offset=0) -> ConsumerRecord:
    return ConsumerRecord(topic="t", partition=0, leader_epoch=0, offset=offset,
                          timestamp=1000, timestamp_type=1, key=key, value=value,
                          headers=[], checksum=None, serialized_key_size=0,
                          serialized_value_size=0, serialized_header_size=0)


def test_cursor_roundtrip():
    positions = {0: 15, 2: 7, 1: 0}
    assert format_cursor(positions) == "0:15,1:0,2:7"
    assert parse_cursor(format_cursor(positions)) == positions


@pytest.mark.parametrize("cursor", ["", "bogus", "0:", "a:1", "0:1,", "0-1"])
def test_invalid_cursor(cursor):
    with pytest.raises(InvalidCursor):
        parse_cursor(cursor)


def test_decode_rdfm_record():
    record = decode_record(make_record(b"CPU", make_value("12.5,\"{}\"", 1234), offset=3))
    assert record.key == "CPU"
    assert record.entry == "12.5,\"{}\""
    assert record.device_timestamp == 1234
    assert record.timestamp == 1000
    assert record.offset == 3


def test_decode_foreign_record():
    """Records not produced by an RDFM client are returned as-is"""
    record = decode_record(make_record(None, b"\xff\xfeplain text"))
    assert record.key is None
    assert record.device_timestamp is None
    assert "plain text" in record.entry


@pytest.fixture
def kafka_app():
    """Flask app context with a configuration pointing at the test broker"""
    app = Flask(__name__)
    conf = configuration.ServerConfig()
    conf.encrypted = False
    conf.disable_api_auth = True
    conf.mgmt_bootstrap_servers = KAFKA_BOOTSTRAP
    app.config["RDFM_CONFIG"] = conf
    with app.app_context():
        yield app


@pytest.fixture
def device_topic():
    """Creates a topic for a random device MAC and fills it with records"""
    mac = ":".join(f"{b:02x}" for b in uuid.uuid4().bytes[:6])
    topic = mac.replace(":", "-")
    admin = KafkaAdminClient(bootstrap_servers=KAFKA_BOOTSTRAP)
    admin.create_topics([NewTopic(topic, num_partitions=1, replication_factor=1)])

    producer = KafkaProducer(bootstrap_servers=KAFKA_BOOTSTRAP)
    now_ms = int(time.time() * 1000)
    for i in range(10):
        key = b"CPU" if i % 2 == 0 else b"MEM"
        producer.send(topic, key=key, value=make_value(str(i), now_ms + i),
                      timestamp_ms=now_ms + i)
    producer.flush()
    producer.close()

    yield mac

    admin.delete_topics([topic])
    admin.close()


@requires_kafka
def test_fetch_missing_topic(kafka_app):
    mac = ":".join(f"{b:02x}" for b in uuid.uuid4().bytes[:6])
    assert fetch_device_records(mac, None, None, None, 100) is None

    # Reading must not create the topic
    admin = KafkaAdminClient(bootstrap_servers=KAFKA_BOOTSTRAP)
    try:
        assert mac.replace(":", "-") not in admin.list_topics()
    finally:
        admin.close()


@requires_kafka
def test_fetch_pages_and_poll(kafka_app, device_topic):
    since = int(time.time() * 1000) - 60_000

    first = fetch_device_records(device_topic, since, None, None, 4)
    assert first is not None
    assert [r.entry for r in first.records] == ["0", "1", "2", "3"]
    assert first.has_more

    rest = fetch_device_records(device_topic, None, first.positions, None, 100)
    assert rest is not None
    assert [r.entry for r in rest.records] == ["4", "5", "6", "7", "8", "9"]
    assert not rest.has_more

    # Polling at the end returns nothing new
    empty = fetch_device_records(device_topic, None, rest.positions, None, 100)
    assert empty is not None
    assert empty.records == []
    assert empty.positions == rest.positions


@requires_kafka
def test_fetch_key_filter(kafka_app, device_topic):
    since = int(time.time() * 1000) - 60_000
    page = fetch_device_records(device_topic, since, None, {"MEM"}, 100)
    assert page is not None
    assert [r.entry for r in page.records] == ["1", "3", "5", "7", "9"]
    assert all(r.key == "MEM" for r in page.records)


@requires_kafka
def test_fetch_since_in_future(kafka_app, device_topic):
    future = int(time.time() * 1000) + 3600_000
    page = fetch_device_records(device_topic, future, None, None, 100)
    assert page is not None
    assert page.records == []
    # The cursor points at the end, so polling picks up new records only
    assert page.positions == {0: 10}
