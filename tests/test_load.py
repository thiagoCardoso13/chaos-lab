from chaoslab import load

HEADER = "metric_name,timestamp,metric_value,check,error,error_code,expected_response,group,method,name,proto,scenario,service,status,subproto,tls_version,url,extra_tags,metadata\n"


def row(t, ms, status):
    return f"http_req_duration,{t},{ms},,,,true,,POST,,HTTP/1.1,orders,,{status},,,http://x,,\n"


def test_percentile():
    assert load.percentile([], 0.5) is None
    assert load.percentile([5], 0.95) == 5
    assert load.percentile(list(range(1, 101)), 0.95) == 95


def test_parse_ignores_other_metrics(tmp_path):
    path = tmp_path / "k6.csv"
    path.write_text(
        HEADER + "http_reqs,100,1,,,,true,,POST,,HTTP/1.1,orders,,201,,,http://x,,\n"
        + row(101, 12.5, 201) + row(100, 8, 500)
    )
    rows = load.parse_requests(path)
    assert [r["status"] for r in rows] == [500, 201]
    assert rows[1]["ms"] == 12.5


def test_summary_splits_the_fault_window():
    rows = []
    for second in range(30):
        status = 500 if 10 <= second < 20 else 201
        for _ in range(2):
            rows.append({"t": 1000 + second, "ms": 10.0 if status == 201 else 5.0, "status": status})
    summary = load.summarise(rows, fault_start=10, fault_end=20)
    assert summary["requests"]["total"] == 60
    assert summary["requests"]["server_errors"] == 20
    assert summary["windows"]["before"]["accepted"] == 20
    assert summary["windows"]["during"]["accepted"] == 0
    assert summary["windows"]["during"]["p95_ms"] is None
    assert summary["windows"]["after"]["p95_ms"] == 10.0
    assert len(summary["timeline"]) == 6
    assert summary["timeline"][2]["failed_per_s"] == 2.0


def test_summary_without_requests_is_empty():
    assert load.summarise([], None, None)["requests"]["total"] == 0
