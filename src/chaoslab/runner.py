"""Run one experiment: load, timed faults, a sampler, then the checks."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from datetime import UTC, datetime

from chaoslab import faults, load, stack, verify
from chaoslab.experiment import Experiment

SAMPLE_EVERY = 1.5  # seconds between two looks at the order database
PINNED_COMMIT_MARK = "kafka-order-services.git#"


def log(message: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def probe(timeout: float = 40) -> None:
    """Place one order and wait for its outcome: the stack must work before a fault is injected."""
    body = json.dumps(
        {
            "customerEmail": f"probe.{int(time.time())}@chaos.test",
            "items": [{"product": "Keyboard", "quantity": 1, "unitPrice": 24.95}],
        }
    ).encode()
    request = urllib.request.Request(
        "http://127.0.0.1:8081/orders", data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        location = json.loads(response.read())["id"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        with urllib.request.urlopen(f"http://127.0.0.1:8081/orders/{location}", timeout=10) as r:
            if json.loads(r.read())["status"] != "PENDING":
                return
        time.sleep(1)
    raise RuntimeError("the stack is not healthy: the probe order never got an outcome")


class Sampler(threading.Thread):
    """Looks at the order database every few seconds: orders waiting and events not yet sent."""

    def __init__(self, run_id: str, started: float):
        super().__init__(daemon=True)
        self.run_id, self.started = run_id, started
        self.samples: list[dict] = []
        self._halt = threading.Event()

    def run(self) -> None:
        query = (
            "select "
            f"(select count(*) from orders where customer_email like '{self.run_id}.%' and status = 'PENDING'),"
            f"(select count(*) from orders where customer_email like '{self.run_id}.%'),"
            "(select count(*) from outbox where sent_at is null)"
        )
        while not self._halt.is_set():
            try:
                pending, total, unsent = (int(x) for x in stack.sql("orders", query)[0])
                self.samples.append(
                    {
                        "t": round(time.time() - self.started, 1),
                        "pending": pending,
                        "total": total,
                        "unsent": unsent,
                    }
                )
            except Exception:  # a sample is lost, the experiment goes on
                pass
            self._halt.wait(SAMPLE_EVERY)

    def stop(self) -> None:
        self._halt.set()
        self.join(timeout=10)


def run_steps(experiment: Experiment, started: float, journal: list[dict]) -> threading.Thread:
    def work() -> None:
        for step in experiment.steps:
            delay = started + step.at - time.time()
            if delay > 0:
                time.sleep(delay)
            at = round(time.time() - started, 1)
            try:
                outcome = faults.apply(step)
                journal.append({"at": at, "do": step.do, "ok": True, "outcome": outcome})
                log(f"t+{at:.0f}s {outcome}")
            except Exception as error:
                journal.append({"at": at, "do": step.do, "ok": False, "outcome": str(error)})
                log(f"t+{at:.0f}s step {step.describe()} failed: {error}")

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def collect_db(run_id: str) -> dict:
    pattern = f"{run_id}.%"
    orders = stack.sql(
        "orders",
        "select count(*), "
        "count(*) filter (where status = 'PENDING'), "
        "count(*) filter (where status = 'CONFIRMED'), "
        "count(*) filter (where status = 'CANCELLED'), "
        "count(*) filter (where (status = 'CONFIRMED' and total_amount > 1000) "
        "or (status = 'CANCELLED' and total_amount <= 1000)) "
        f"from orders where customer_email like '{pattern}'",
    )[0]
    total, pending, confirmed, cancelled, wrong = (int(x) for x in orders)
    ids = [r[0] for r in stack.sql("orders", f"select id from orders where customer_email like '{pattern}'")]
    payments = 0
    if ids:
        array = "array[" + ",".join(f"'{i}'" for i in ids) + "]::uuid[]"
        payments = stack.scalar("payments", f"select count(*) from payments where order_id = any({array})")
    notifications = stack.scalar(
        "notifications", f"select count(*) from notifications where recipient like '{pattern}'"
    )
    return {
        "orders_total": total,
        "orders_pending": pending,
        "confirmed": confirmed,
        "cancelled": cancelled,
        "wrong_outcome": wrong,
        "payments": payments,
        "notifications": notifications,
        "orders_without_payment": max(total - payments, 0),
        "orders_without_notification": max(total - notifications, 0),
        "outbox_unsent": stack.scalar("orders", "select count(*) from outbox where sent_at is null"),
    }


def environment() -> dict:
    info = json.loads(stack.compose("version", "--format", "json", check=False) or "{}")
    return {
        "compose": info.get("version"),
        "services_source": "pinned commit of kafka-order-services (see compose.yaml)",
    }


def run(experiment: Experiment) -> dict:
    run_id = f"{experiment.name}-{datetime.now(UTC):%m%d%H%M%S}"
    log(f"== {experiment.name}: {experiment.title}")
    faults.cleanup()
    stack.compose("up", "-d", "--wait", check=False)
    probe()
    dead_before = stack.dead_letter_count()
    published_before = stack.topic_end_offsets("orders.placed")

    process, csv_path = load.start(run_id, experiment.rate, experiment.duration)
    try:
        started = load.wait_first_request(csv_path, process)
        log(f"load running: {experiment.rate} orders/s for {experiment.duration} s")
        sampler = Sampler(run_id, started)
        sampler.start()
        journal: list[dict] = []
        steps = run_steps(experiment, started, journal)

        process.wait(timeout=experiment.duration + 120)
        load_end = time.time()
        log("load finished, waiting for the system to settle")

        settled_at = None
        deadline = load_end + experiment.settle_timeout
        while time.time() < deadline:
            last = sampler.samples[-1] if sampler.samples else None
            if (
                not steps.is_alive()
                and last
                and last["t"] > load_end - started
                and last["pending"] == 0
                and last["unsent"] == 0
            ):
                settled_at = time.time()
                break
            time.sleep(1)
        sampler.stop()
        steps.join(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
        faults.cleanup()

    recovery = round(settled_at - load_end, 1) if settled_at else None
    db = collect_db(run_id)
    dead = max(stack.dead_letter_count() - dead_before, 0)
    summary = load.summarise(
        load.parse_requests(csv_path), experiment.fault_start, experiment.fault_end
    )
    data = {
        "requests": summary["requests"],
        "windows": summary["windows"],
        "db": db,
        "dead_letters": dead,
        "events_published": max(stack.topic_end_offsets("orders.placed") - published_before, 0),
        "recovery_seconds": recovery,
        "settled": settled_at is not None,
        "settle_wait_seconds": round((settled_at or time.time()) - load_end, 1),
    }
    checks = verify.evaluate(experiment.expect, data)
    result = {
        "experiment": experiment.to_dict(),
        "run_id": run_id,
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "verdict": verify.verdict(checks),
        "checks": checks,
        "data": data,
        "steps": journal,
        "timeline": summary["timeline"],
        "samples": sampler.samples,
    }
    log(f"verdict: hypothesis {result['verdict']}")
    for item in checks:
        log(f"  {'ok  ' if item['ok'] else 'FAIL'} {item['label']}: {item['detail']}")
    return result
