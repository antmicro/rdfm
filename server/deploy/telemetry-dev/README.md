# Telemetry development setup

A lightweight environment for working on the telemetry features of the RDFM
management server and frontend, without building a device image or setting
up TLS, Keycloak and the authentication scheme of the
[demo Kafka deployment](../pubsub-demo/README.md).

It consists of:

* a single-node, plaintext Kafka broker,
* the RDFM management server, built from the local sources, with encryption and
  API authentication disabled and the Kafka integration enabled,
* the [`rdfm-telemetry-faker`](../../../tools/rdfm-telemetry-faker) device, which
  authenticates with the server like the RDFM Linux client and produces fake
  telemetry,
* the frontend, run with the Vite development server.

```{warning}
Nothing here is secured, do not use it outside of development.
```

## Start Kafka and the server

From the repository root:

```sh
docker compose -f server/deploy/telemetry-dev/docker-compose.yml up --build
```

The broker is reachable from the host at `localhost:9094`, the server at
`http://127.0.0.1:5000`.

The broker has an authorizer enabled, with all (anonymous) connections treated
as a super user. The server always manages ACLs on device topics, which fails
on a broker without an authorizer.

## Run the fake device

```sh
cd tools/rdfm-telemetry-faker
pipx install .   # or: poetry install && poetry run rdfm-telemetry-faker ...
rdfm-telemetry-faker --server http://127.0.0.1:5000 --backfill-minutes 30
```

The device waits for approval. Accept it in the frontend (Devices, pending
devices) or with `rdfm-mgmt devices auth 02:00:00:00:00:01`. Once accepted, it
leases a topic and starts producing records: CPU, memory and filesystem usage in
the format of the default loggers (`tools/loggers`), a JSON report like the
`sysstat` demo, and client log messages. See its [README](../../../tools/rdfm-telemetry-faker/README.md)
for options.

## Run the frontend

Without API authentication, the frontend still expects an access token. Any
token with the `rdfm_admin_rw` role works, since the server does not verify it.

```sh
cd frontend
npm install
VITE_SERVER_URL=http://127.0.0.1:5000 VITE_RDFM_BACKEND=false npm run dev
```

Log in by opening the login callback with an unsigned token (with the
`rdfm_admin_rw` role) in the URL. The leading `dev=1` parameter is needed,
the callback expects the token not to be the first parameter:

```
http://localhost:5173/auth_data#dev=1&access_token=eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0=.eyJzdWIiOiJkZXYtdXNlciIsInByZWZlcnJlZF91c2VybmFtZSI6ImRldiIsInJlYWxtX2FjY2VzcyI6eyJyb2xlcyI6WyJyZGZtX2FkbWluX3J3Il19fQ==.
```

The telemetry of a device is shown in the *Telemetry* tab of its page, e.g.
`http://localhost:5173/devices/02:00:00:00:00:01?tab=telemetry`.

`VITE_RDFM_BACKEND=false` overrides the value in `frontend/.env`, which is meant
for the frontend served by the server under `/api/static/frontend`.

## Inspecting Kafka directly

The broker contains the standard Kafka CLI tools, for example:

```sh
docker compose -f server/deploy/telemetry-dev/docker-compose.yml exec broker \
    /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server broker:9092 \
    --topic 02-00-00-00-00-01 --from-beginning --property print.key=true
```

The records can also be read through the server:

```sh
curl 'http://127.0.0.1:5000/api/v1/pubsub/device/02:00:00:00:00:01/records?keys=CPU&limit=20'
```
