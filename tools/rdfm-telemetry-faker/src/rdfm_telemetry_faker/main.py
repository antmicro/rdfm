"""Fake RDFM device that produces telemetry to Kafka.

Behaves like an RDFM Linux client with telemetry enabled: it authenticates
with the management server, leases a Kafka topic and produces records with
the logger name as the key and a protobuf `log` message as the value.
"""

import argparse
import logging
import random
import signal
import threading
import time
from pathlib import Path
from typing import Optional

from google.protobuf.timestamp_pb2 import Timestamp
from kafka import KafkaProducer

from rdfm_telemetry_faker.device import FakeDevice, load_or_create_key
from rdfm_telemetry_faker.generators import (
    ClientLogSource,
    SysstatSource,
    cpu_source,
    fs_source,
    mem_source,
)
from rdfm_telemetry_faker.log_pb2 import log as LogMessage  # type: ignore[attr-defined]

log = logging.getLogger("rdfm-telemetry-faker")

ALL_SOURCES = ["CPU", "MEM", "FS", "SYSSTAT", "RDFM-log"]
DEFAULT_SOURCES = ["CPU", "MEM", "FS", "SYSSTAT", "RDFM-log"]


def encode_record(entry: str, device_time: float) -> bytes:
    ts = Timestamp()
    ts.FromNanoseconds(int(device_time * 1e9))
    msg = LogMessage(entry=entry)
    msg.device_time.CopyFrom(ts)
    return msg.SerializeToString()


class TelemetrySender:
    """Thread-safe Kafka producer that follows the device token's lifetime."""

    def __init__(self, device: FakeDevice, bootstrap: str, topic: str,
                 security: str, cacert: Optional[str]):
        self.device = device
        self.bootstrap = bootstrap.split(",")
        self.topic = topic
        self.security = security
        self.cacert = cacert
        self.lock = threading.Lock()
        self.producer = self._create_producer()
        self.sent = 0

    def _create_producer(self) -> KafkaProducer:
        opts: dict = dict(
            bootstrap_servers=self.bootstrap,
            acks=1,
            linger_ms=500,
            compression_type="gzip",
            retries=2,
        )
        if self.security == "sasl_ssl":
            # Same scheme as the Linux client: SASL/PLAIN, MAC + device JWT
            opts.update(
                security_protocol="SASL_SSL",
                sasl_mechanism="PLAIN",
                sasl_plain_username=self.device.mac,
                sasl_plain_password=self.device.token,
                ssl_cafile=self.cacert,
            )
        return KafkaProducer(**opts)

    def _refresh_if_needed(self) -> None:
        if not self.device.token_expiring():
            return
        self.device.wait_for_approval(retry_interval=5)
        if self.security == "sasl_ssl":
            # The token is the SASL password, reconnect with the new one
            log.info("Recreating Kafka producer with a fresh token")
            self.producer.close(timeout=10)
            self.producer = self._create_producer()

    def send(self, key: str, entry: str, device_time: float) -> None:
        with self.lock:
            self._refresh_if_needed()
            self.producer.send(
                self.topic,
                key=key.encode(),
                value=encode_record(entry, device_time),
                timestamp_ms=int(device_time * 1000),
            )
            self.sent += 1
            log.debug("%s: %s", key, entry)

    def close(self) -> None:
        with self.lock:
            self.producer.flush(timeout=10)
            self.producer.close(timeout=10)


def build_sources(names: list[str], cpu_cores: int) -> dict:
    factories = {
        "CPU": lambda: cpu_source(cpu_cores),
        "MEM": mem_source,
        "FS": fs_source,
        "SYSSTAT": SysstatSource,
        "RDFM-log": ClientLogSource,
    }
    return {name: factories[name]() for name in names}


def emit_run(sender: TelemetrySender, name: str, source, duration: int,
             end_time: float) -> None:
    """Send the lines of one logger run, as the client would capture them."""
    if isinstance(source, ClientLogSource):
        key, msg = source.next()
        sender.send(key, msg, end_time)
        return
    for i, line in enumerate(source.run(duration)):
        # Lines are read one by one from the pipe, microseconds apart
        sender.send(name, line, end_time + i * 1e-5)


def backfill(sender: TelemetrySender, sources: dict, minutes: float,
             tick: float, duration: int) -> None:
    now = time.time()
    t = now - minutes * 60
    runs = 0
    while t < now:
        for name, source in sources.items():
            emit_run(sender, name, source, duration, t + duration)
        t += tick
        runs += 1
    sender.producer.flush()
    log.info("Backfilled %d runs per logger (%s minutes)", runs, minutes)


def logger_loop(sender: TelemetrySender, name: str, source, tick: float,
                duration: int, stop: threading.Event) -> None:
    # Spread loggers a bit, as they would not start in the same instant
    if stop.wait(random.uniform(0, 1)):
        return
    next_run = time.monotonic()
    while not stop.is_set():
        run_len = 0 if isinstance(source, (ClientLogSource, SysstatSource)) else duration
        # The real logger process runs for `duration` seconds, then prints
        if stop.wait(run_len):
            return
        try:
            emit_run(sender, name, source, duration, time.time())
        except Exception as e:  # keep the other loggers running
            log.error("Logger %s: failed to send: %s", name, e)
        next_run += tick
        stop.wait(max(0.0, next_run - time.monotonic()))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Fake RDFM device producing telemetry to Kafka.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--server", default="http://127.0.0.1:5000",
                   help="RDFM management server URL")
    p.add_argument("--mac", default="02:00:00:00:00:01",
                   help="MAC address the fake device identifies with")
    p.add_argument("--key-file", type=Path,
                   help="RSA private key of the device, created if missing "
                        "(default: ./fake-device-<mac>.pem)")
    p.add_argument("--devtype", default="fake-x86_64",
                   help="value of rdfm.hardware.devtype")
    p.add_argument("--sw-version", default="v1",
                   help="value of rdfm.software.version")
    p.add_argument("--cacert",
                   help="CA certificate for HTTPS to the server and TLS to Kafka")
    p.add_argument("--kafka-bootstrap",
                   help="override the bootstrap servers handed out by the server")
    p.add_argument("--kafka-security", choices=["plaintext", "sasl_ssl"],
                   default="plaintext",
                   help="plaintext for the dev setup; sasl_ssl to authenticate "
                        "like the real client (requires --cacert)")
    p.add_argument("--loggers", default=",".join(DEFAULT_SOURCES),
                   help=f"comma separated subset of: {', '.join(ALL_SOURCES)}")
    p.add_argument("--tick", type=float, default=15,
                   help="seconds between logger runs (`tick` in loggers.conf)")
    p.add_argument("--duration", type=int, default=10,
                   help="samples per default-logger run (`-duration=N`)")
    p.add_argument("--cpu-cores", type=int, default=0,
                   help="emulate `-cpu all`, adding per-core columns")
    p.add_argument("--backfill-minutes", type=float, default=0,
                   help="first send this much past data (device timestamps "
                        "in the past)")
    p.add_argument("-v", "--verbose", action="store_true",
                   help="log every produced record")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if not args.verbose:
        logging.getLogger("kafka").setLevel(logging.WARNING)

    names = [n.strip() for n in args.loggers.split(",") if n.strip()]
    unknown = set(names) - set(ALL_SOURCES)
    if unknown:
        raise SystemExit(f"Unknown loggers: {', '.join(sorted(unknown))}")
    if args.kafka_security == "sasl_ssl" and not args.cacert:
        raise SystemExit("--kafka-security sasl_ssl requires --cacert")

    key_file = args.key_file or Path(f"fake-device-{args.mac.replace(':', '-')}.pem")
    device = FakeDevice(args.server, args.mac, load_or_create_key(key_file),
                        args.devtype, args.sw_version, args.cacert)
    device.wait_for_approval(retry_interval=5)

    lease = device.request_topic()
    bootstrap = args.kafka_bootstrap or lease.bootstrap_servers
    sender = TelemetrySender(device, bootstrap, lease.topic,
                             args.kafka_security, args.cacert)

    sources = build_sources(names, args.cpu_cores)
    if args.backfill_minutes > 0:
        backfill(sender, sources, args.backfill_minutes, args.tick, args.duration)

    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    threads = [
        threading.Thread(target=logger_loop, name=name, daemon=True,
                         args=(sender, name, src, args.tick, args.duration, stop))
        for name, src in sources.items()
    ]
    for t in threads:
        t.start()
    log.info("Producing %s to topic %s every %ss, Ctrl+C to stop",
             ", ".join(names), lease.topic, args.tick)

    last_report = time.monotonic()
    while not stop.wait(1):
        if time.monotonic() - last_report >= 60:
            log.info("%d records sent so far", sender.sent)
            last_report = time.monotonic()

    for t in threads:
        t.join(timeout=2)
    sender.close()
    log.info("Stopped, %d records sent", sender.sent)


if __name__ == "__main__":
    main()
