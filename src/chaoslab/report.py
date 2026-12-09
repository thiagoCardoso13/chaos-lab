"""Build one self-contained HTML page (no scripts, inline SVG charts) from results/*.json."""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

from chaoslab.experiment import load_all

W, PANEL_H, LEFT, RIGHT, TOP = 760, 96, 52, 12, 8

STYLE = """
:root{--bg:#fff;--fg:#1a1d21;--muted:#5b6470;--line:#d9dee4;--card:#f6f8fa;--ok:#1a7f4b;--bad:#b42318;
--c1:#1a7f4b;--c2:#b42318;--c3:#2563eb;--c4:#c2670a;--fault:rgba(180,35,24,.10)}
@media (prefers-color-scheme:dark){:root{--bg:#0f1317;--fg:#e6e9ec;--muted:#9aa5b1;--line:#2b333b;--card:#171c21;
--ok:#4cc38a;--bad:#ff8b7e;--c1:#4cc38a;--c2:#ff8b7e;--c3:#7aa7ff;--c4:#f0a84f;--fault:rgba(255,139,126,.13)}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,sans-serif}
main{max-width:820px;margin:0 auto;padding:32px 20px 80px}
h1{font-size:1.9rem;margin:0 0 .3rem}h2{font-size:1.3rem;margin:2.6rem 0 .4rem}h3{margin:0}
p{margin:.5rem 0}.muted{color:var(--muted)}.lead{font-size:1.05rem}
table{width:100%;border-collapse:collapse;font-size:.9rem;margin:1rem 0}
th,td{padding:.45rem .5rem;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-weight:600;color:var(--muted)}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.tag{display:inline-block;padding:.05rem .5rem;border-radius:99px;font-size:.78rem;font-weight:600;border:1px solid}
.held{color:var(--ok);border-color:var(--ok)}.rejected{color:var(--bad);border-color:var(--bad)}
section.exp{border:1px solid var(--line);background:var(--card);border-radius:10px;padding:16px 18px;margin:1.2rem 0}
.head{display:flex;justify-content:space-between;gap:12px;align-items:baseline;flex-wrap:wrap}
blockquote{margin:.6rem 0;padding:.1rem .9rem;border-left:3px solid var(--line);color:var(--muted)}
ul.checks{list-style:none;padding:0;margin:.6rem 0;font-size:.92rem}
ul.checks li{padding:.15rem 0}.mark{display:inline-block;width:1.4em;font-weight:700}
.ok .mark{color:var(--ok)}.fail .mark{color:var(--bad)}
.finding{border-left:3px solid var(--c4);padding:.2rem .9rem;margin:.8rem 0;background:var(--bg)}
svg{width:100%;height:auto;display:block;margin:.6rem 0}svg text{fill:var(--muted);font:11px system-ui,sans-serif}
.legend{font-size:.82rem;color:var(--muted)}.legend b{font-weight:600}
code{font:.9em ui-monospace,monospace}details{margin:.4rem 0;font-size:.88rem}
"""


def fmt(value, unit: str = "", digits: int = 0) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}{unit}"


def scale(values_min: float, values_max: float, out_min: float, out_max: float):
    span = (values_max - values_min) or 1.0
    return lambda v: out_min + (v - values_min) / span * (out_max - out_min)


def polyline(points: list[tuple[float, float]], css: str) -> str:
    if len(points) < 2:
        return ""
    data = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    return f'<polyline fill="none" stroke="var({css})" stroke-width="1.8" points="{data}"/>'


def panel(index: int, title: str, series: list[tuple[str, list[tuple[float, float]]]], x_max: float,
          fault: tuple[float, float] | None, y_unit: str = "") -> str:
    top = TOP + index * (PANEL_H + 22)
    xs = scale(0, x_max, LEFT, W - RIGHT)
    y_max = max([y for _, pts in series for _, y in pts] + [1.0])
    ys = scale(0, y_max, top + PANEL_H, top)
    parts = [f'<text x="{LEFT}" y="{top - 1}" style="font-weight:600">{escape(title)}</text>']
    if fault:
        x0, x1 = xs(fault[0]), xs(fault[1])
        parts.append(f'<rect x="{x0:.1f}" y="{top}" width="{x1 - x0:.1f}" height="{PANEL_H}" fill="var(--fault)"/>')
    parts.append(f'<line x1="{LEFT}" y1="{top + PANEL_H}" x2="{W - RIGHT}" y2="{top + PANEL_H}" stroke="var(--line)"/>')
    parts.append(f'<line x1="{LEFT}" y1="{top}" x2="{LEFT}" y2="{top + PANEL_H}" stroke="var(--line)"/>')
    parts.append(f'<text x="{LEFT - 6}" y="{top + 8}" text-anchor="end">{y_max:.0f}{y_unit}</text>')
    parts.append(f'<text x="{LEFT - 6}" y="{top + PANEL_H}" text-anchor="end">0</text>')
    for css, points in series:
        parts.append(polyline([(xs(x), ys(y)) for x, y in points], css))
    return "".join(parts)


def chart(result: dict) -> str:
    exp, timeline, samples = result["experiment"], result["timeline"], result["samples"]
    if not timeline and not samples:
        return ""
    x_max = max([p["t"] + 5 for p in timeline] + [s["t"] for s in samples] + [1.0])
    fault = (exp["fault_start"], exp["fault_end"]) if exp["fault_start"] is not None else None
    accepted = [(p["t"] + 2.5, p["accepted_per_s"]) for p in timeline]
    failed = [(p["t"] + 2.5, p["failed_per_s"]) for p in timeline]
    p95 = [(p["t"] + 2.5, p["p95_ms"]) for p in timeline if p["p95_ms"] is not None]
    pending = [(s["t"], s["pending"]) for s in samples]
    unsent = [(s["t"], s["unsent"]) for s in samples]
    height = TOP + 3 * (PANEL_H + 22) + 14
    body = (
        panel(0, "Orders per second: accepted (green), failed (red)", [("--c1", accepted), ("--c2", failed)], x_max, fault)
        + panel(1, "p95 latency of accepted orders (ms)", [("--c3", p95)], x_max, fault)
        + panel(2, "Orders waiting for an outcome (blue), events not yet sent (orange)", [("--c3", pending), ("--c4", unsent)], x_max, fault)
    )
    ticks = "".join(
        f'<text x="{scale(0, x_max, LEFT, W - RIGHT)(t):.1f}" y="{height - 2}" text-anchor="middle">{t}s</text>'
        for t in range(0, int(x_max) + 1, 20)
    )
    label = "Timeline of the experiment; the shaded band is the fault window." if fault else "Timeline of the experiment."
    return f'<svg viewBox="0 0 {W} {height}" role="img" aria-label="{label}">{body}{ticks}</svg>'


def summary_row(result: dict) -> str:
    exp, data = result["experiment"], result["data"]
    req = data["requests"]
    rate = req["accepted"] / req["total"] if req["total"] else 0
    windows = data["windows"]
    during = windows.get("during") or windows.get("all") or {}
    return (
        f'<tr><td><a href="#{exp["name"]}">{escape(exp["title"])}</a></td>'
        f'<td><span class="tag {result["verdict"]}">{result["verdict"]}</span></td>'
        f'<td class="n">{rate:.1%}</td><td class="n">{fmt(during.get("p95_ms"), " ms")}</td>'
        f'<td class="n">{fmt(data["recovery_seconds"], " s")}</td>'
        f'<td class="n">{data["dead_letters"]}</td></tr>'
    )


def section(result: dict) -> str:
    exp, data = result["experiment"], result["data"]
    checks = "".join(
        f'<li class="{"ok" if c["ok"] else "fail"}"><span class="mark">{"✓" if c["ok"] else "✗"}</span>'
        f'{escape(c["label"])} <span class="muted">— {escape(c["detail"])}</span></li>'
        for c in result["checks"]
    )
    journal = "".join(
        f'<li><code>t+{s["at"]:.0f}s</code> {escape(s["outcome"])}</li>' for s in result["steps"]
    )
    extra = []
    published = data.get("events_published")
    if published is not None and data["db"]["orders_total"] and not any(
        s["do"] == "poison" for s in exp["steps"]
    ):
        repeated = published - data["db"]["orders_total"]
        extra.append(f"{published} order events published for {data['db']['orders_total']} orders"
                     + (f" ({repeated} sent more than once)" if repeated > 0 else ""))
    windows = data["windows"]
    if "during" in windows:
        d, b = windows["during"], windows["before"]
        extra.append(
            f"before the fault p95 {fmt(b.get('p95_ms'), ' ms')}, during {fmt(d.get('p95_ms'), ' ms')}; "
            f"{d['accepted']} of {d['total']} requests accepted during the fault"
        )
    finding = f'<div class="finding"><b>Finding.</b> {escape(exp["finding"])}</div>' if exp.get("finding") else ""
    notes = f'<p class="muted">{escape(exp["notes"])}</p>' if exp.get("notes") else ""
    return f"""
<section class="exp" id="{exp["name"]}">
  <div class="head"><h3>{escape(exp["title"])}</h3><span class="tag {result["verdict"]}">hypothesis {result["verdict"]}</span></div>
  <blockquote>{escape(exp["hypothesis"])}</blockquote>
  <p class="muted">{exp["rate"]} orders/s for {exp["duration"]} s · <code>chaoslab run {exp["name"]}</code></p>
  {chart(result)}
  <ul class="checks">{checks}</ul>
  <p class="muted">{" · ".join(escape(e) for e in extra)}</p>
  {finding}{notes}
  <details><summary>What was injected</summary><ul>{journal or "<li>nothing</li>"}</ul></details>
</section>"""


def build(results_dir: Path, target: Path) -> None:
    results = [json.loads(p.read_text()) for p in sorted(results_dir.glob("*.json"))]
    if not results:
        return
    # Findings are written after the runs, so they come from the experiment files, not the results.
    findings = {e.name: e.finding for e in load_all()}
    for result in results:
        result["experiment"]["finding"] = findings.get(result["experiment"]["name"], "")
    order = {"baseline": 0}
    results.sort(key=lambda r: (order.get(r["experiment"]["name"], 1), r["experiment"]["name"]))
    held = sum(r["verdict"] == "held" for r in results)
    finished = max(r["finished_at"] for r in results)[:10]
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Chaos lab: resilience report</title><style>{STYLE}</style></head>
<body><main>
<h1>Resilience report</h1>
<p class="lead">What happens to an event-driven order system when its dependencies fail, measured under load.
{held} of {len(results)} hypotheses held. Run on {finished}.</p>
<p class="muted">The system under test is <a href="https://github.com/thiagoCardoso13/kafka-order-services">kafka-order-services</a>
(three Java services, Kafka, one PostgreSQL each). Every experiment states a hypothesis, drives constant load with k6,
injects a fault with Toxiproxy or Docker, waits for the system to settle and then checks the databases directly.
A rejected hypothesis is a finding, not a failure of the lab. Everything ran on one laptop, so read the numbers as relative.</p>
<table><thead><tr><th>Experiment</th><th>Hypothesis</th><th class="n">Accepted</th><th class="n">p95 in fault</th><th class="n">Recovery</th><th class="n">Dead letters</th></tr></thead>
<tbody>{"".join(summary_row(r) for r in results)}</tbody></table>
<p class="muted">Accepted: requests answered 201 over the whole run. Recovery: seconds from the end of the load until no order is
waiting and no event is unsent.</p>
{"".join(section(r) for r in results)}
</main></body></html>
"""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page)
