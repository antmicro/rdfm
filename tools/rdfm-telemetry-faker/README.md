# rdfm-telemetry-faker

A fake RDFM device producing telemetry, for developing and testing the
telemetry features of the RDFM management server and frontend without building
and emulating a device image.

It behaves like the [RDFM Linux client](../../devices/linux-client) with
telemetry enabled:

1. authenticates with the management server (`/api/v1/auth/device`, requests
   signed with the device's RSA key), waiting until the device is accepted,
2. leases a Kafka topic (`/api/v1/pubsub/request_topic`),
3. produces records to that topic, with the logger name as the key and a
   protobuf `log` message ([log.proto](../../devices/linux-client/protos/log.proto))
   as the value.

The produced data imitates real loggers:

| Key | Imitates | Entries |
|-----|----------|---------|
| `CPU`, `MEM`, `FS` | the default loggers ([tools/loggers](../loggers)) | a CSV header, then one value line per second of the run, all captured at the end of the run |
| `SYSSTAT` | the CPU usage demo from meta-antmicro (`sadf -j` output) | one JSON document per run |
| `RDFM-info`, `RDFM-warning`, `RDFM-error` | client logs forwarded by the logrus hook | one message per run |

## Setup

```sh
pipx install .
```

Or run it in place with Poetry:

```sh
poetry install
poetry run rdfm-telemetry-faker --help
```

## Usage

For the [telemetry development setup](../../server/deploy/telemetry-dev):

```sh
rdfm-telemetry-faker --server http://127.0.0.1:5000
```

Accept the device when it asks for it, in the frontend or with:

```sh
rdfm-mgmt devices auth 02:00:00:00:00:01
```

Useful options:

* `--mac` - MAC address of the device, run several fakers with different MACs to
  have several devices. The RSA key is stored in `fake-device-<mac>.pem` in the
  current directory (`--key-file`), keep it to avoid accepting the device again.
* `--tick`, `--duration` - how often loggers run and how many samples a default
  logger run produces, like `tick` and `-duration=` in `loggers.conf`.
* `--loggers` - which loggers to emulate, e.g. `--loggers CPU,MEM`.
* `--cpu-cores N` - emulate `loggers -cpu all`, adding per-core columns.
* `--backfill-minutes N` - start by sending N minutes of past data. The device
  timestamps are in the past, but the broker assigns current timestamps on
  arrival.
* `--kafka-bootstrap` - override the bootstrap servers handed out by the server,
  e.g. when the server and the broker run in containers.
* `--kafka-security sasl_ssl --cacert CA.crt` - authenticate with Kafka like the
  real client (SASL/PLAIN with the MAC address and device token), for the
  [demo Kafka deployment](../../server/deploy/pubsub-demo).

## Regenerating the protobuf module

```sh
make generate
```
