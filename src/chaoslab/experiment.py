"""Experiment definitions: a hypothesis, a load, timed faults and what must hold afterwards."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from chaoslab.stack import ROOT

EXPERIMENTS_DIR = ROOT / "experiments"

ACTIONS = {
    "toxic": {"proxy", "type"},
    "disable": {"proxy"},
    "enable": {"proxy"},
    "heal": set(),
    "stop": {"target"},
    "start": {"target"},
    "kill": {"target"},
    "restart": {"target"},
    "poison": {"topic", "payload"},
}

DEFAULT_EXPECT = {
    "min_accept_rate": 0.99,  # share of requests answered 201
    "max_stuck": 0,  # orders still PENDING once the system had time to settle
    "max_dead_letters": 0,  # records that ended in a dead-letter topic
    "max_recovery": 60.0,  # seconds from the end of the load until everything is settled
}


@dataclass
class Step:
    at: float
    do: str
    params: dict = field(default_factory=dict)

    def describe(self) -> str:
        detail = " ".join(f"{k}={v}" for k, v in self.params.items() if k != "payload")
        return f"{self.do} {detail}".strip()


@dataclass
class Experiment:
    name: str
    title: str
    hypothesis: str
    rate: int
    duration: int
    fault_start: float | None
    fault_end: float | None
    settle_timeout: int
    expect: dict
    steps: list[Step]
    notes: str = ""
    finding: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "hypothesis": self.hypothesis,
            "rate": self.rate,
            "duration": self.duration,
            "fault_start": self.fault_start,
            "fault_end": self.fault_end,
            "settle_timeout": self.settle_timeout,
            "expect": self.expect,
            "steps": [{"at": s.at, "do": s.do, **s.params} for s in self.steps],
            "notes": self.notes,
            "finding": self.finding,
        }


def parse(raw: dict) -> Experiment:
    for key in ("name", "title", "hypothesis", "rate", "duration"):
        if key not in raw:
            raise ValueError(f"experiment is missing '{key}'")
    steps = []
    for item in raw.get("steps", []):
        item = dict(item)
        at, do = item.pop("at", None), item.pop("do", None)
        if at is None or do not in ACTIONS:
            raise ValueError(f"{raw['name']}: bad step {item!r}")
        missing = ACTIONS[do] - item.keys()
        if missing:
            raise ValueError(f"{raw['name']}: step '{do}' needs {sorted(missing)}")
        if at < 0:
            raise ValueError(f"{raw['name']}: step time must not be negative")
        steps.append(Step(float(at), do, item))
    steps.sort(key=lambda s: s.at)
    unknown = set(raw.get("expect", {})) - DEFAULT_EXPECT.keys()
    if unknown:
        raise ValueError(f"{raw['name']}: unknown expectations {sorted(unknown)}")
    fault_start, fault_end = raw.get("fault_start"), raw.get("fault_end")
    if (fault_start is None) != (fault_end is None):
        raise ValueError(f"{raw['name']}: give both fault_start and fault_end, or neither")
    if fault_start is not None and not 0 <= fault_start < fault_end <= raw["duration"]:
        raise ValueError(f"{raw['name']}: the fault window must sit inside the load")
    return Experiment(
        name=raw["name"],
        title=raw["title"],
        hypothesis=raw["hypothesis"].strip(),
        rate=int(raw["rate"]),
        duration=int(raw["duration"]),
        fault_start=fault_start,
        fault_end=fault_end,
        settle_timeout=int(raw.get("settle_timeout", 150)),
        expect={**DEFAULT_EXPECT, **raw.get("expect", {})},
        steps=steps,
        notes=raw.get("notes", "").strip(),
        finding=raw.get("finding", "").strip(),
    )


def load(path: Path) -> Experiment:
    with path.open("rb") as handle:
        return parse(tomllib.load(handle))


def load_all(directory: Path = EXPERIMENTS_DIR) -> list[Experiment]:
    return [load(path) for path in sorted(directory.glob("*.toml"))]
