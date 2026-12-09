"""Thin wrappers around `docker compose`: SQL, Kafka tools and container control."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# name -> (compose service, user, database)
DATABASES = {
    "orders": ("postgres", "orders", "orders"),
    "payments": ("payment-postgres", "payments", "payments"),
    "notifications": ("notification-postgres", "notifications", "notifications"),
}

DEAD_LETTER_TOPICS = (
    "orders.placed.payment-service.dlt",
    "payments.results.order-service.dlt",
    "payments.results.notification-service.dlt",
)

KAFKA_BIN = "/opt/kafka/bin"


class StackError(RuntimeError):
    pass


def compose(*args: str, input: str | None = None, check: bool = True, timeout: int = 300) -> str:
    result = subprocess.run(
        ["docker", "compose", *args],
        cwd=ROOT,
        input=input,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if check and result.returncode != 0:
        raise StackError(f"docker compose {' '.join(args)} failed: {result.stderr.strip()[-500:]}")
    return result.stdout


def sql(database: str, statement: str) -> list[list[str]]:
    """Run SQL directly against a database container (not through Toxiproxy), rows as strings."""
    service, user, name = DATABASES[database]
    out = compose(
        "exec", "-T", service, "psql", "-U", user, "-d", name, "-At", "-F", "|", input=statement + ";\n"
    )
    return [line.split("|") for line in out.splitlines() if line]


def scalar(database: str, statement: str) -> int:
    rows = sql(database, statement)
    return int(rows[0][0]) if rows else 0


def kafka_exec(*args: str, input: str | None = None, check: bool = True) -> str:
    return compose("exec", "-T", "kafka", *args, input=input, check=check)


def topic_end_offsets(topic: str) -> int:
    """Total number of records ever written to a topic (0 when it does not exist yet)."""
    out = kafka_exec(
        f"{KAFKA_BIN}/kafka-get-offsets.sh",
        "--bootstrap-server",
        "localhost:9092",
        "--topic",
        topic,
        check=False,
    )
    total = 0
    for line in out.splitlines():
        parts = line.strip().split(":")
        if len(parts) == 3 and parts[2].isdigit():
            total += int(parts[2])
    return total


def dead_letter_count() -> int:
    return sum(topic_end_offsets(topic) for topic in DEAD_LETTER_TOPICS)


def container_action(action: str, service: str) -> None:
    """start, stop, kill or restart one compose service."""
    compose(action, service)


def service_state(service: str) -> dict:
    out = compose("ps", "--format", "json", service, check=False)
    for line in out.splitlines():
        if line.strip():
            return json.loads(line)
    return {}


def produce_raw(topic: str, payload: str) -> None:
    kafka_exec(
        f"{KAFKA_BIN}/kafka-console-producer.sh",
        "--bootstrap-server",
        "localhost:9092",
        "--topic",
        topic,
        input=payload + "\n",
    )
