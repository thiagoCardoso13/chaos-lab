"""k6 load generation and analysis of its per-request CSV output."""

from __future__ import annotations

import csv
import subprocess
import time
from pathlib import Path

from chaoslab.stack import ROOT

OUT_DIR = ROOT / "out"
BUCKET = 5  # seconds per point on the timeline


def start(run_id: str, rate: int, duration: int) -> tuple[subprocess.Popen, Path]:
    OUT_DIR.mkdir(exist_ok=True)
    # The k6 container runs as another user (on Linux hosts such as CI) and writes its CSV here.
    OUT_DIR.chmod(0o777)
    csv_path = OUT_DIR / f"{run_id}.csv"
    csv_path.unlink(missing_ok=True)
    process = subprocess.Popen(
        [
            "docker", "compose", "--profile", "tools", "run", "--rm", "--no-deps", "-T",
            "-e", f"RUN_ID={run_id}", "-e", f"RATE={rate}", "-e", f"DURATION={duration}",
            "k6", "run", "--quiet", "--out", f"csv=/out/{run_id}.csv", "/load/orders.js",
        ],  # fmt: skip
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    return process, csv_path


def wait_first_request(csv_path: Path, process: subprocess.Popen, timeout: float = 90) -> float:
    """Block until k6 has sent its first request; returns the runner's clock at that moment."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"k6 exited early: {(process.stderr.read() or '')[-400:]}")
        if csv_path.exists() and csv_path.stat().st_size > 400:
            return time.time()
        time.sleep(0.2)
    raise RuntimeError("k6 did not start sending requests")


def parse_requests(csv_path: Path) -> list[dict]:
    """One dict per HTTP request: time (s, epoch), latency in ms and the HTTP status (0 = no answer)."""
    rows = []
    with csv_path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            if row["metric_name"] != "http_req_duration":
                continue
            rows.append(
                {
                    "t": float(row["timestamp"]),
                    "ms": float(row["metric_value"]),
                    "status": int(row["status"] or 0),
                }
            )
    rows.sort(key=lambda r: r["t"])
    return rows


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def summarise(rows: list[dict], fault_start: float | None, fault_end: float | None) -> dict:
    """Request counts and latency, overall and inside the fault window (seconds since the first request)."""
    if not rows:
        empty = {"total": 0, "accepted": 0, "client_errors": 0, "server_errors": 0, "no_answer": 0}
        return {"requests": empty, "windows": {}, "timeline": []}
    t0 = rows[0]["t"]

    def counts(subset: list[dict]) -> dict:
        return {
            "total": len(subset),
            "accepted": sum(1 for r in subset if r["status"] == 201),
            "client_errors": sum(1 for r in subset if 400 <= r["status"] < 500),
            "server_errors": sum(1 for r in subset if r["status"] >= 500),
            "no_answer": sum(1 for r in subset if r["status"] == 0),
        }

    def window(subset: list[dict]) -> dict:
        ok = [r["ms"] for r in subset if r["status"] == 201]
        return {
            **counts(subset),
            "p50_ms": percentile(ok, 0.50),
            "p95_ms": percentile(ok, 0.95),
        }

    windows = {}
    if fault_start is not None:
        before = [r for r in rows if r["t"] - t0 < fault_start]
        during = [r for r in rows if fault_start <= r["t"] - t0 < fault_end]
        after = [r for r in rows if r["t"] - t0 >= fault_end]
        windows = {"before": window(before), "during": window(during), "after": window(after)}
    else:
        windows = {"all": window(rows)}

    timeline = []
    last = int((rows[-1]["t"] - t0) // BUCKET)
    for bucket in range(last + 1):
        lo, hi = bucket * BUCKET, (bucket + 1) * BUCKET
        subset = [r for r in rows if lo <= r["t"] - t0 < hi]
        ok = [r["ms"] for r in subset if r["status"] == 201]
        timeline.append(
            {
                "t": lo,
                "accepted_per_s": len(ok) / BUCKET,
                "failed_per_s": (len(subset) - len(ok)) / BUCKET,
                "p95_ms": percentile(ok, 0.95),
            }
        )
    return {"requests": counts(rows), "windows": windows, "timeline": timeline}
