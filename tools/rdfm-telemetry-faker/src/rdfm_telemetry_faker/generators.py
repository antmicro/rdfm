"""Fake telemetry sources.

Each source produces, per run, the list of lines the RDFM Linux client
would capture from a real logger process. Every line becomes a separate
telemetry record keyed by the logger name.

The default loggers (tools/loggers) print a CSV header, then one value line
per second of the run, all flushed when the process exits:

    cpu:all,tags
    12.5,"{}"
    13.1,"{}"
    ...
    <empty line, from the final Println>
"""

import json
import random
from dataclasses import dataclass, field


def go_float(value: float) -> str:
    """Format a float the way Go's fmt.Sprint does (shortest repr, no `.0`)."""
    if value == int(value) and abs(value) < 1e21:
        return str(int(value))
    return repr(value)


def tags_csv(tags: dict[str, str]) -> str:
    """Encode tags the way tools/loggers does: JSON in a quoted CSV field."""
    encoded = json.dumps(tags, separators=(",", ":")).replace('"', '""')
    return f'"{encoded}"'


@dataclass
class RandomWalk:
    """Bounded random walk with occasional spikes, to make charts readable."""

    low: float
    high: float
    value: float
    step: float
    spike_chance: float = 0.0
    spike_size: float = 0.0
    _spike_left: int = field(default=0, init=False)

    def next(self) -> float:
        self.value += random.uniform(-self.step, self.step)
        self.value = min(max(self.value, self.low), self.high)
        current = self.value
        if self._spike_left > 0:
            self._spike_left -= 1
            current = min(current + self.spike_size, self.high)
        elif random.random() < self.spike_chance:
            self._spike_left = random.randint(2, 6)
        return current


class DefaultLoggerSource:
    """Emulates one invocation of tools/loggers with a single driver flag."""

    def __init__(self, name: str, columns: list[str], walks: list[RandomWalk],
                 tags: dict[str, str]):
        self.name = name
        self.columns = columns
        self.walks = walks
        self.tags = tags

    def run(self, duration: int) -> list[str]:
        lines = ["".join(f"{c}," for c in self.columns) + "tags"]
        for i in range(duration):
            values = "".join(f"{go_float(w.next())}," for w in self.walks)
            # Tags are only attached to the first record, then reset
            lines.append(values + tags_csv(self.tags if i == 0 else {}))
        lines.append("")
        return lines


def cpu_source(cores: int) -> DefaultLoggerSource:
    """`loggers -cpu` (cores == 0) or `loggers -cpu all` (per-core columns)."""
    per_core = [
        RandomWalk(0, 100, random.uniform(5, 30), 8, spike_chance=0.04, spike_size=50)
        for _ in range(cores)
    ]
    total = RandomWalk(0, 100, 15, 5, spike_chance=0.03, spike_size=45)
    columns = ["cpu:all"] + [f"cpu:{i}" for i in range(cores)]
    return DefaultLoggerSource("CPU", columns, [total] + per_core, {})


def mem_source() -> DefaultLoggerSource:
    return DefaultLoggerSource(
        "MEM", ["mem"], [RandomWalk(20, 90, 42, 0.6, spike_chance=0.01, spike_size=15)],
        {"total mem": str(8 * 1024**3)},
    )


def fs_source() -> DefaultLoggerSource:
    return DefaultLoggerSource(
        "FS", ["fs:/"], [RandomWalk(10, 99, 57, 0.05)],
        {"total disk": str(32 * 1024**3)},
    )


class SysstatSource:
    """Emulates the CPU demo from meta-antmicro (sadc/sadf piped through jq):
    one JSON line per run."""

    name = "SYSSTAT"

    def __init__(self):
        self.usr = RandomWalk(0, 100, 10, 4, spike_chance=0.05, spike_size=40)
        self.sys = RandomWalk(0, 30, 3, 1)

    def run(self, duration: int) -> list[str]:
        usr, sys_ = round(self.usr.next(), 2), round(self.sys.next(), 2)
        report = {"sysstat": {"hosts": [{
            "nodename": "rdfm-fake-device", "sysname": "Linux",
            "machine": "x86_64", "number-of-cpus": 4,
            "statistics": [{"cpu-load": [{
                "cpu": "all", "usr": usr, "nice": 0, "sys": sys_, "iowait": 0,
                "irq": 0, "soft": 0, "steal": 0, "guest": 0, "gnice": 0,
                "idle": round(max(0.0, 100 - usr - sys_), 2),
            }]}],
        }]}}
        return [json.dumps(report, separators=(",", ":"))]


class ClientLogSource:
    """Emulates RDFM client log messages forwarded by its logrus hook
    (records keyed `RDFM-<level>`)."""

    MESSAGES = [
        ("info", "Checking for updates..."),
        ("info", "No updates available"),
        ("info", "Telemetry: logSendLoop: KafkaRunner ClientLoop graceful exit, rerunning"),
        ("warning", "Failed to fetch update metadata: connection reset by peer"),
        ("error", "logger CPU: /usr/bin/loggers: unsuccessful exit: exit status 1"),
    ]
    WEIGHTS = [10, 10, 2, 2, 1]

    name = "RDFM-log"

    def next(self) -> tuple[str, str]:
        level, msg = random.choices(self.MESSAGES, self.WEIGHTS)[0]
        return f"RDFM-{level}", msg
