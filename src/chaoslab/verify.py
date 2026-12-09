"""Turn what an experiment measured into pass/fail checks."""

from __future__ import annotations


def check(check_id: str, label: str, ok: bool, detail: str) -> dict:
    return {"id": check_id, "label": label, "ok": bool(ok), "detail": detail}


def evaluate(expect: dict, data: dict) -> list[dict]:
    req, db = data["requests"], data["db"]
    accepted, total = req["accepted"], req["total"]
    rate = accepted / total if total else 0.0
    stored_without_ack = max(db["orders_total"] - accepted, 0)
    recovery = data.get("recovery_seconds")

    checks = [
        check(
            "no_lost_orders",
            "No accepted order was lost",
            db["orders_total"] >= accepted,
            f"{accepted} accepted with 201, {db['orders_total']} stored"
            + (f" ({stored_without_ack} stored although the client saw an error)" if stored_without_ack else ""),
        ),
        check(
            "availability",
            f"At least {expect['min_accept_rate']:.0%} of requests accepted",
            rate >= expect["min_accept_rate"],
            f"{rate:.1%} accepted ({accepted} of {total})",
        ),
        check(
            "settled",
            "Every order reached an outcome",
            db["orders_pending"] <= expect["max_stuck"] and data["settled"],
            f"{db['orders_pending']} still PENDING, {db['outbox_unsent']} events unsent after "
            f"{data['settle_wait_seconds']:.0f} s of waiting",
        ),
        check(
            "correct_outcome",
            "Outcome matches the amount (over 1000 EUR is cancelled)",
            db["wrong_outcome"] == 0,
            f"{db['wrong_outcome']} orders with the wrong outcome",
        ),
        check(
            "payment_per_order",
            "Exactly one payment per order",
            db["orders_without_payment"] == 0,
            f"{db['orders_without_payment']} orders without a payment record",
        ),
        check(
            "notification_per_order",
            "Exactly one notification per order",
            db["orders_without_notification"] == 0,
            f"{db['orders_without_notification']} orders without a notification",
        ),
        check(
            "dead_letters",
            f"At most {expect['max_dead_letters']} dead letters",
            data["dead_letters"] <= expect["max_dead_letters"],
            f"{data['dead_letters']} records reached a dead-letter topic",
        ),
    ]
    if recovery is not None:
        checks.append(
            check(
                "recovery",
                f"Settled within {expect['max_recovery']:.0f} s after the load stopped",
                recovery <= expect["max_recovery"],
                f"{recovery:.0f} s",
            )
        )
    else:
        checks.append(
            check(
                "recovery",
                f"Settled within {expect['max_recovery']:.0f} s after the load stopped",
                False,
                "did not settle before the timeout",
            )
        )
    return checks


def verdict(checks: list[dict]) -> str:
    return "held" if all(c["ok"] for c in checks) else "rejected"
