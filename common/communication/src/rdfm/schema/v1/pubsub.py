from dataclasses import field
import marshmallow_dataclass
import marshmallow
from typing import ClassVar, List, Optional, Type


@marshmallow_dataclass.dataclass
class LeaseTopicResponse():
    """Represents a reponse to a topic lease request
    """
    bootstrap_servers: str = field(metadata={"required": True})
    topic: str = field(metadata={"required": True})
    Schema: ClassVar[Type[marshmallow.Schema]] = marshmallow.Schema


@marshmallow_dataclass.dataclass
class CheckTopicResponse:
    """Represents a response to a topic check request
    """
    topic: str = field(metadata={"required": True})
    write: bool = field(metadata={"required": True})
    idempotent_write: bool = field(metadata={"required": True})


@marshmallow_dataclass.dataclass
class TelemetryRecordsParameters:
    """Represents GET parameters passed to the device telemetry records route
    """
    # Broker timestamp (UNIX millis) to start reading from. Ignored if
    # `cursor` is given. Defaults to the last 15 minutes.
    since: Optional[int] = field(metadata={"required": False})
    # Opaque cursor returned by a previous request, continues right after
    # the last returned record.
    cursor: Optional[str] = field(metadata={"required": False})
    # Comma separated list of keys (logger names) to return
    keys: Optional[str] = field(metadata={"required": False})
    # Maximum number of records returned
    limit: Optional[int] = field(metadata={"required": False})
    Schema: ClassVar[Type[marshmallow.Schema]] = marshmallow.Schema


@marshmallow_dataclass.dataclass
class TelemetryRecord:
    """Represents a single telemetry record produced by a device
    """
    partition: int = field(metadata={"required": True})
    offset: int = field(metadata={"required": True})
    key: Optional[str] = field(metadata={"required": True})
    # Timestamp assigned to the record by Kafka (UNIX millis)
    timestamp: int = field(metadata={"required": True})
    # Timestamp at which the device captured the entry (UNIX millis)
    device_timestamp: Optional[int] = field(metadata={"required": True})
    entry: str = field(metadata={"required": True})
    Schema: ClassVar[Type[marshmallow.Schema]] = marshmallow.Schema


@marshmallow_dataclass.dataclass
class TelemetryRecordsResponse:
    """Represents a page of telemetry records produced by a device
    """
    topic: str = field(metadata={"required": True})
    records: List[TelemetryRecord] = field(metadata={"required": True})
    # Pass to the next request to continue reading
    cursor: str = field(metadata={"required": True})
    # Whether more records were available than returned
    has_more: bool = field(metadata={"required": True})
    Schema: ClassVar[Type[marshmallow.Schema]] = marshmallow.Schema
