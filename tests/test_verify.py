from chaoslab import verify
from chaoslab.experiment import DEFAULT_EXPECT


def data(**overrides):
    base = {
        "requests": {"total": 100, "accepted": 100},
        "db": {
            "orders_total": 100, "orders_pending": 0, "outbox_unsent": 0, "wrong_outcome": 0,
            "orders_without_payment": 0, "orders_without_notification": 0,
        },
        "dead_letters": 0, "recovery_seconds": 3.0, "settled": True, "settle_wait_seconds": 3.0,
    }
    for key, value in overrides.items():
        section, _, field = key.partition("__")
        if field:
            base[section] = {**base[section], field: value}
        else:
            base[key] = value
    return base


def failed(checks):
    return {c["id"] for c in checks if not c["ok"]}


def test_a_clean_run_holds():
    checks = verify.evaluate(DEFAULT_EXPECT, data())
    assert failed(checks) == set()
    assert verify.verdict(checks) == "held"


def test_orders_that_were_acknowledged_but_not_stored_are_lost():
    assert failed(verify.evaluate(DEFAULT_EXPECT, data(db__orders_total=98))) == {"no_lost_orders"}


def test_stored_without_acknowledgement_is_not_a_loss():
    checks = verify.evaluate(DEFAULT_EXPECT, data(requests__accepted=97, db__orders_total=100))
    assert "no_lost_orders" not in failed(checks)
    assert any("stored although" in c["detail"] for c in checks)


def test_stuck_orders_fail_settling_and_recovery():
    checks = verify.evaluate(
        DEFAULT_EXPECT, data(db__orders_pending=12, settled=False, recovery_seconds=None)
    )
    assert failed(checks) == {"settled", "recovery"}


def test_dead_letters_respect_the_limit():
    allowed = {**DEFAULT_EXPECT, "max_dead_letters": 1}
    assert failed(verify.evaluate(allowed, data(dead_letters=1))) == set()
    assert failed(verify.evaluate(allowed, data(dead_letters=2))) == {"dead_letters"}


def test_availability_threshold_is_configurable():
    low = data(requests__accepted=60, db__orders_total=60)
    assert failed(verify.evaluate(DEFAULT_EXPECT, low)) == {"availability"}
    assert failed(verify.evaluate({**DEFAULT_EXPECT, "min_accept_rate": 0.5}, low)) == set()
    assert verify.verdict(verify.evaluate(DEFAULT_EXPECT, low)) == "rejected"


def test_missing_payment_or_notification_is_reported():
    checks = verify.evaluate(
        DEFAULT_EXPECT, data(db__orders_without_payment=2, db__orders_without_notification=1)
    )
    assert failed(checks) == {"payment_per_order", "notification_per_order"}


def test_slow_recovery_fails():
    assert failed(verify.evaluate(DEFAULT_EXPECT, data(recovery_seconds=75.0))) == {"recovery"}
