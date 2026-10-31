"""Reading device telemetry from Kafka.

Devices produce telemetry records to their own topic (see
`device_mgmt.pubsub`). Each record is keyed by the name of the logger that
produced it, and its value is a protobuf `log` message (devices/linux-client/
protos/log.proto).

The management server reads these topics on behalf of API users. Reads are
stateless: no consumer group is joined and no offsets are committed. Callers
page through a topic with an opaque cursor instead.
"""
import time
from dataclasses import dataclass
from typing import Optional

from google.protobuf.message import DecodeError
from kafka import KafkaConsumer, TopicPartition
from kafka.consumer.fetcher import ConsumerRecord

from device_mgmt.protos.log_pb2 import log as LogMessage  # type: ignore[attr-defined]
from device_mgmt.pubsub import mgmt_connection_kwargs
from device_mgmt.pubsub_acl import device_mac_to_topic_name
from rdfm.schema.v1.pubsub import TelemetryRecord


""" Upper bound on the time spent reading records in a single request """
READ_BUDGET_S = 5.0
""" Timeout of a single poll on the consumer """
POLL_TIMEOUT_MS = 500


@dataclass
class TelemetryPage:
    topic: str
    records: list[TelemetryRecord]
    # Next offset to read, per partition
    positions: dict[int, int]
    has_more: bool


class InvalidCursor(ValueError):
    pass


def parse_cursor(cursor: str) -> dict[int, int]:
    """Parse a cursor of the form `<partition>:<offset>[,...]`."""
    try:
        positions = {}
        for part in cursor.split(","):
            partition, offset = part.split(":")
            positions[int(partition)] = int(offset)
        return positions
    except ValueError:
        raise InvalidCursor(f"invalid cursor: {cursor}")


def format_cursor(positions: dict[int, int]) -> str:
    return ",".join(f"{p}:{o}" for p, o in sorted(positions.items()))


def decode_record(record: ConsumerRecord) -> TelemetryRecord:
    key = (record.key.decode("utf-8", errors="replace")
           if record.key is not None else None)
    device_timestamp: Optional[int] = None
    value: bytes = record.value or b""
    try:
        msg = LogMessage.FromString(value)
        entry = msg.entry
        if msg.HasField("device_time"):
            device_timestamp = msg.device_time.ToMilliseconds()
    except DecodeError:
        # Not something produced by an RDFM client, show it as-is
        entry = value.decode("utf-8", errors="replace")

    return TelemetryRecord(partition=record.partition,
                           offset=record.offset,
                           key=key,
                           timestamp=record.timestamp,
                           device_timestamp=device_timestamp,
                           entry=entry)


def fetch_device_records(device_mac: str,
                         since_ms: Optional[int],
                         cursor: Optional[dict[int, int]],
                         keys: Optional[set[str]],
                         limit: int) -> Optional[TelemetryPage]:
    """
    Read a page of telemetry records produced by a device.

    Args:
        device_mac: MAC address of the device.
        since_ms: Broker timestamp (UNIX millis) to start reading from,
                  used when no cursor is given.
        cursor: Partition -> offset to continue reading from.
        keys: If given, only records with these keys are returned.
        limit: Maximum number of returned records.

    Returns:
        A page of records, or None if the device does not have a topic.
    """
    topic = device_mac_to_topic_name(device_mac)
    consumer = KafkaConsumer(**mgmt_connection_kwargs(),
                             client_id="rdfm-server-telemetry",
                             group_id=None,
                             enable_auto_commit=False,
                             # Reading must never create a topic for a device
                             allow_auto_create_topics=False)
    try:
        partitions = consumer.partitions_for_topic(topic)
        if not partitions:
            return None

        tps = [TopicPartition(topic, p) for p in sorted(partitions)]
        consumer.assign(tps)
        beginning = consumer.beginning_offsets(tps)
        end = consumer.end_offsets(tps)

        if cursor is not None:
            # Records before the beginning might have been removed by retention
            start = {tp: max(cursor.get(tp.partition, beginning[tp]), beginning[tp])
                     for tp in tps}
        else:
            if since_ms is None:
                since_ms = int((time.time() - 15 * 60) * 1000)
            found = consumer.offsets_for_times({tp: since_ms for tp in tps})
            start = {tp: found[tp].offset if found[tp] is not None else end[tp]
                     for tp in tps}

        for tp in tps:
            consumer.seek(tp, start[tp])

        def remaining() -> bool:
            return any(consumer.position(tp) < end[tp] for tp in tps)

        records: list[TelemetryRecord] = []
        deadline = time.monotonic() + READ_BUDGET_S
        while len(records) < limit and remaining() and time.monotonic() < deadline:
            batch = consumer.poll(timeout_ms=POLL_TIMEOUT_MS,
                                  max_records=limit - len(records))
            for tp_records in batch.values():
                for record in tp_records:
                    if keys is not None and (record.key or b"").decode(
                            "utf-8", errors="replace") not in keys:
                        continue
                    records.append(decode_record(record))

        records.sort(key=lambda r: (r.timestamp, r.partition, r.offset))
        return TelemetryPage(topic=topic,
                             records=records,
                             positions={tp.partition: consumer.position(tp) for tp in tps},
                             has_more=remaining())
    finally:
        consumer.close(autocommit=False)
