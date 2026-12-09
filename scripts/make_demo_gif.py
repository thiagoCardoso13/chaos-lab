"""Render docs/demo.gif from the recorded results (results/*.json)."""

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 1200, 675
MONO = "/System/Library/Fonts/Menlo.ttc"
WHITE, GREEN, RED, YELLOW, GREY, BLUE = "#e6edf3", "#3fb950", "#ff7b72", "#d29922", "#8b949e", "#58a6ff"


def font(size):
    return ImageFont.truetype(MONO, size)


def text_frame(blocks):
    image = Image.new("RGB", (W, H), "#0d1117")
    draw = ImageDraw.Draw(image)
    y = 48
    for text, colour, size in blocks:
        draw.text((56, y), text, fill=colour, font=font(size))
        y += int(size * 1.7)
    return image


def chart_frame(result, caption):
    """Accepted/failed orders per second and the backlog, with the fault window shaded."""
    image = Image.new("RGB", (W, H), "#0d1117")
    d = ImageDraw.Draw(image)
    exp = result["experiment"]
    d.text((56, 36), exp["title"], fill=WHITE, font=font(30))
    d.text((56, 84), caption, fill=GREY, font=font(20))
    timeline, samples = result["timeline"], result["samples"]
    x_max = max([p["t"] + 5 for p in timeline] + [s["t"] for s in samples])

    def panel(top, height, title, series, colours):
        left, right = 90, W - 56
        d.text((left, top - 26), title, fill=WHITE, font=font(18))
        if exp["fault_start"] is not None:
            x0 = left + exp["fault_start"] / x_max * (right - left)
            x1 = left + exp["fault_end"] / x_max * (right - left)
            d.rectangle([x0, top, x1, top + height], fill="#2d1517")
        d.line([left, top + height, right, top + height], fill="#30363d")
        y_max = max([y for points in series for _, y in points] + [1])
        d.text((20, top - 4), f"{y_max:.0f}", fill=GREY, font=font(16))
        for points, colour in zip(series, colours, strict=True):
            xy = [(left + x / x_max * (right - left), top + height - y / y_max * height) for x, y in points]
            if len(xy) > 1:
                d.line(xy, fill=colour, width=3)

    ok = [(p["t"] + 2.5, p["accepted_per_s"]) for p in timeline]
    bad = [(p["t"] + 2.5, p["failed_per_s"]) for p in timeline]
    panel(170, 170, "orders per second: accepted (green), failed (red)", [ok, bad], [GREEN, RED])
    waiting = [(s["t"], s["pending"]) for s in samples]
    unsent = [(s["t"], s["unsent"]) for s in samples]
    panel(420, 170, "orders waiting for an outcome (blue), events unsent (yellow)", [waiting, unsent], [BLUE, YELLOW])
    d.text((56, 625), f"x axis: 0 to {x_max:.0f} s; shaded band = fault", fill=GREY, font=font(16))
    return image


def main():
    results = {p.stem: json.loads(p.read_text()) for p in (ROOT / "results").glob("*.json")}
    intro = text_frame([
        ("Chaos lab", WHITE, 40), ("", GREY, 12),
        ("Break an event-driven order system on purpose,", WHITE, 24),
        ("under load, and check the databases afterwards.", WHITE, 24), ("", GREY, 18),
        ("k6 load  +  Toxiproxy / Docker faults  +  SQL checks", BLUE, 22),
        ("Kafka, 3 Java services, 3 PostgreSQL databases", GREY, 22),
    ])
    frames, durations = [intro], [3000]
    steps = [
        ("kafka-outage", "Kafka stopped for 30 s: the outbox keeps accepting orders, the backlog drains after"),
        ("order-service-crash", "order-service killed with SIGKILL: events sent twice, still one payment per order"),
        ("slow-order-db", "200 ms of database latency: the one hypothesis that failed (no backpressure)"),
    ]
    for name, caption in steps:
        if name in results:
            frames.append(chart_frame(results[name], caption))
            durations.append(5500)
    table = [("Resilience report", WHITE, 34), ("", GREY, 12)]
    table.append((f"{'experiment':30}{'hypothesis':12}{'accepted':>9}", GREY, 20))
    for name in sorted(results):
        r = results[name]
        req = r["data"]["requests"]
        colour = GREEN if r["verdict"] == "held" else RED
        table.append((f"{name:30}{r['verdict']:12}{req['accepted'] / req['total']:>9.1%}", colour, 19))
    frames.append(text_frame(table))
    durations.append(7000)
    frames[0].save(ROOT / "docs" / "demo.gif", save_all=True, append_images=frames[1:], duration=durations, loop=0)
    frames[1].save(ROOT / "out" / "card.jpg", quality=90)


main()
