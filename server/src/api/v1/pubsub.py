from flask import Blueprint, current_app
from auth.device import DeviceToken
from device_mgmt.pubsub import RdfmKafkaAdminClient
from api.v1.common import api_error
from api.v1.middleware import (
    device_api,
    check_device_permission,
    deserialize_schema_from_params,
)
from rdfm.permissions import (
        READ_PERMISSION,
        UPDATE_PERMISSION,
)
from rdfm.schema.v1.pubsub import (
        LeaseTopicResponse,
        CheckTopicResponse,
        TelemetryRecordsParameters,
        TelemetryRecordsResponse,
)
from device_mgmt.telemetry import (
        InvalidCursor,
        fetch_device_records,
        format_cursor,
        parse_cursor,
)
import server
import configuration
import models.device
import traceback
from kafka.errors import TopicAuthorizationFailedError
import logging

log = logging.getLogger(__name__)


pubsub_blueprint: Blueprint = Blueprint("rdfm-server-pubsub", __name__)


@pubsub_blueprint.route("/api/v1/pubsub/request_topic", methods=["POST"])
@device_api
def lease_topic(device_token: DeviceToken):
    """Ask a management server to lease a topic from a Kafka cluster.

    The management server creates and/or sets ACLs on a topic so that the requesting device
    is able to produce to it. The topic name is derived from the MAC address of a device.

    :status 200: no error, responded with a leased topic
    :status 401: device did not provide authorization data,
                 or the authorization has expired

    :>json string bootstrap_servers: Address(es) for a client to bootstrap a connection with brokers
    :>json string topic: The derived topic name for the devie to produce to


    **Example Request**

    .. sourcecode:: http

        POST /api/v1/pubsub/request_topic HTTP/1.1
        Accept: application/json
        Authorization: Bearer token=placeholder.device.token

    **Example Response**

    .. sourcecode:: http

        HTTP/1.1 200 OK
        Server: Werkzeug/3.0.4 Python/3.11.4
        Date: Mon, 08 Dec 2025 12:06:31 GMT
        Content-Type: application/json
        Content-Length: 64
        Connection: close

        {"bootstrap_servers":"192.168.230.44:9093","topic":"02-42-ac-13-00-05"}
    """
    try:
        conf: configuration.ServerConfig = current_app.config["RDFM_CONFIG"]

        admin = RdfmKafkaAdminClient.quick_create()
        resp = LeaseTopicResponse(bootstrap_servers=conf.dev_bootstrap_servers,
                                  topic=admin.lease_topic_for_device(device_token.device_id))
        return LeaseTopicResponse.Schema().dump(resp), 200
    except Exception as e:
        traceback.print_exc()
        log.error("Exception during lease topic: %s", repr(e))
        return api_error("topic leasing failed", 500)


@pubsub_blueprint.route("/api/v1/pubsub/device/<int:identifier>")
@check_device_permission(READ_PERMISSION)
def check_topic(identifier: int):
    """Ask a management server to check if a device is able to produce to its topic.

    :param identifier: device identifier
    :status 200: no error, responded with a leased topic
    :status 204: device exists but it does not have an asssociated topic
    :status 401: user did not provide authorization data,
                 or the authorization has expired
    :status 404: device with the specified identifier does not exist

    :>json string topic: The derived topic name from the device MAC
    :>json boolean write: Denotes whether the device can write to the topic
    :>json boolean idempotent_write: Denotes whether the device can idempotently write to the topic


    **Example Request**

    .. sourcecode:: http

        GET /api/v1/pubsub/device/1 HTTP/1.1
        Accept: */*

    **Example Response**

    .. sourcecode:: http

        HTTP/1.1 200 OK
        Server: Werkzeug/3.0.4 Python/3.11.4
        Date: Mon, 08 Dec 2025 11:53:22 GMT
        Content-Type: application/json
        Content-Length: 67
        Connection: close

        {"idempotent_write":true,"topic":"02-42-ac-13-00-05","write":true}
    """
    try:
        conf: configuration.ServerConfig = current_app.config["RDFM_CONFIG"]

        dev: Optional[
                models.device.Device
        ] = server.instance._devices_db.fetch_one(identifier)
        if dev is None:
            return api_error("device does not exist", 404)

        admin = RdfmKafkaAdminClient.quick_create()
        status = admin.device_topic_status(dev.mac_address)
        if status:
            resp = CheckTopicResponse(topic=status.topic_name,
                                      write=status.can_write(),
                                      idempotent_write=status.can_idempotent_write())
            return CheckTopicResponse.Schema().dump(resp), 200
        else:
            return {}, 204  # device exists, but doesn't have a topic
    except Exception as e:
        traceback.print_exc()
        log.error("Exception during check topic: %s", repr(e))
        return api_error("topic checking failed", 500)


@pubsub_blueprint.route("/api/v1/pubsub/device/<int:identifier>", methods=["DELETE"])
@check_device_permission(UPDATE_PERMISSION)  # As this isn't really deleting anything
def confiscate_topic(identifier: int):
    """Ask a management server to confiscate a topic from a device.

    :param identifier: device identifier
    :status 200: no error, confiscated the topic
    :status 401: user did not provide authorization data,
                 or the authorization has expired
    :status 404: device with the specified identifier does not exist

    **Example Request**

    .. sourcecode:: http

        DELETE /api/v1/pubsub/device/1 HTTP/1.1
        Accept: */*

    **Example Response**

    .. sourcecode:: http

        HTTP/1.1 200 OK
        Server: Werkzeug/3.0.4 Python/3.11.4
        Date: Mon, 08 Dec 2025 12:00:55 GMT
        Content-Type: application/json
        Content-Length: 3
        Connection: close

        {}
    """
    try:
        conf: configuration.ServerConfig = current_app.config["RDFM_CONFIG"]

        dev: Optional[
                models.device.Device
        ] = server.instance._devices_db.fetch_one(identifier)
        if dev is None:
            return api_error("device does not exist", 404)

        admin = RdfmKafkaAdminClient.quick_create()
        admin.confiscate_topic_from_device(dev.mac_address)
        return {}, 200
    except Exception as e:
        traceback.print_exc()
        log.error("Exception during confiscate topic: %s", repr(e))
        return api_error("topic confiscating failed", 500)


""" Default and maximum number of records returned by the records route """
RECORDS_DEFAULT_LIMIT = 5000
RECORDS_MAX_LIMIT = 20000


@pubsub_blueprint.route("/api/v1/pubsub/device/<string:mac_address>/records")
@check_device_permission(READ_PERMISSION)
@deserialize_schema_from_params(schema_dataclass=TelemetryRecordsParameters,
                                key="params")
def fetch_records(mac_address: str, params: TelemetryRecordsParameters):
    """Read telemetry records produced by a device to its topic.

    Records are returned in pages, oldest first. To read everything since a
    point in time, start with `since` and keep passing the returned `cursor`
    while `has_more` is true. To poll for new records, keep passing the
    latest `cursor`.

    :param mac_address: device MAC address
    :query since: broker timestamp (UNIX millis) to start reading from,
                  ignored if `cursor` is given; defaults to 15 minutes ago
    :query cursor: cursor returned by a previous request
    :query keys: comma separated list of record keys (logger names) to return
    :query limit: maximum number of records to return
                  (default 5000, at most 20000)
    :status 200: no error
    :status 204: device exists but it does not have an associated topic
    :status 400: invalid parameters
    :status 401: user did not provide authorization data,
                 or the authorization has expired
    :status 403: user was authorized, but did not have permission
                 to read device telemetry
    :status 404: device with the specified MAC address does not exist
    :status 500: reading the topic failed, e.g. the server's Kafka principal
                 is not authorized to read device topics

    :>json string topic: the device topic
    :>json string cursor: pass as `cursor` to continue reading
    :>json boolean has_more: whether more records are available right away
    :>jsonarr integer partition: topic partition of the record
    :>jsonarr integer offset: offset of the record within the partition
    :>jsonarr string key: record key, the name of the logger
    :>jsonarr integer timestamp: Kafka timestamp of the record (UNIX millis)
    :>jsonarr integer device_timestamp: time at which the device captured
                                        the entry (UNIX millis), may be null
    :>jsonarr string entry: the captured entry

    **Example Request**

    .. sourcecode:: http

        GET /api/v1/pubsub/device/02:42:ac:13:00:05/records?keys=CPU&limit=2 HTTP/1.1
        Accept: application/json

    **Example Response**

    .. sourcecode:: http

        HTTP/1.1 200 OK
        Content-Type: application/json

        {
            "topic": "02-42-ac-13-00-05",
            "cursor": "0:1727",
            "has_more": true,
            "records": [
                {
                    "partition": 0,
                    "offset": 1715,
                    "key": "CPU",
                    "timestamp": 1775643636020,
                    "device_timestamp": 1775643636017,
                    "entry": "cpu:all,tags"
                },
                {
                    "partition": 0,
                    "offset": 1716,
                    "key": "CPU",
                    "timestamp": 1775643636020,
                    "device_timestamp": 1775643636017,
                    "entry": "0.31250000021827873,\"{}\""
                }
            ]
        }
    """
    try:
        dev = server.instance._devices_db.get_device_data(mac_address)
        if dev is None:
            return api_error("device does not exist", 404)

        limit = params.limit if params.limit is not None else RECORDS_DEFAULT_LIMIT
        if not 0 < limit <= RECORDS_MAX_LIMIT:
            return api_error(f"limit must be between 1 and {RECORDS_MAX_LIMIT}", 400)

        try:
            cursor = parse_cursor(params.cursor) if params.cursor else None
        except InvalidCursor as e:
            return api_error(str(e), 400)

        keys = ({k for k in params.keys.split(",") if k}
                if params.keys else None)

        page = fetch_device_records(dev.mac_address, params.since, cursor, keys, limit)
        if page is None:
            return {}, 204  # device exists, but doesn't have a topic

        resp = TelemetryRecordsResponse(topic=page.topic,
                                        records=page.records,
                                        cursor=format_cursor(page.positions),
                                        has_more=page.has_more)
        return TelemetryRecordsResponse.Schema().dump(resp), 200
    except TopicAuthorizationFailedError:
        log.error("Telemetry records fetch for %s: the server's Kafka principal "
                  "is not authorized to read device topics (it needs the Describe and Read "
                  "operations on them)", mac_address)
        return api_error("the management server is not authorized to read device topics", 500)
    except Exception as e:
        traceback.print_exc()
        log.error("Exception during telemetry records fetch: %s", repr(e))
        return api_error("fetching telemetry records failed", 500)
