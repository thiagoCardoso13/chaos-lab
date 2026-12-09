import json

from chaoslab import report
from chaoslab.experiment import parse


def result(name="demo", ok=True):
    exp = parse({
        "name": name, "title": "Demo <fault>", "hypothesis": "it holds", "rate": 5, "duration": 30,
        "fault_start": 10, "fault_end": 20,
    }).to_dict()
    window = {"total": 10, "accepted": 10, "p50_ms": 5.0, "p95_ms": 9.0}
    return {
        "experiment": exp, "run_id": f"{name}-1", "finished_at": "2026-12-09T10:00:00+00:00",
        "verdict": "held" if ok else "rejected",
        "checks": [{"id": "x", "label": "A check", "ok": ok, "detail": "detail"}],
        "data": {
            "requests": {"total": 30, "accepted": 30}, "windows": {"before": window, "during": window, "after": window},
            "db": {"orders_total": 30}, "dead_letters": 0, "recovery_seconds": 2.0, "events_published": 31,
        },
        "steps": [{"at": 10.0, "do": "stop", "ok": True, "outcome": "stop kafka"}],
        "timeline": [{"t": 0, "accepted_per_s": 5.0, "failed_per_s": 0.0, "p95_ms": 9.0},
                     {"t": 5, "accepted_per_s": 5.0, "failed_per_s": 0.0, "p95_ms": 11.0}],
        "samples": [{"t": 1.0, "pending": 2, "total": 5, "unsent": 0},
                    {"t": 3.0, "pending": 0, "total": 10, "unsent": 0}],
    }


def test_report_is_one_escaped_page_with_a_chart(tmp_path):
    results = tmp_path / "results"
    results.mkdir()
    (results / "a.json").write_text(json.dumps(result("a")))
    (results / "b.json").write_text(json.dumps(result("b", ok=False)))
    target = tmp_path / "docs" / "index.html"
    report.build(results, target)
    html = target.read_text()
    assert "1 of 2 hypotheses held" in html
    assert "Demo &lt;fault&gt;" in html and "Demo <fault>" not in html
    assert html.count("<svg") == 2
    assert "1 sent more than once" in html
    assert "<script" not in html


def test_report_without_results_writes_nothing(tmp_path):
    report.build(tmp_path, tmp_path / "index.html")
    assert not (tmp_path / "index.html").exists()
