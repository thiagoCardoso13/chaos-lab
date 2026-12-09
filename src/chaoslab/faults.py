"""Apply one experiment step to the running stack."""

from __future__ import annotations

from chaoslab import stack, toxiproxy
from chaoslab.experiment import Step


def apply(step: Step) -> str:
    """Run the step and return a short description of what happened."""
    p = step.params
    match step.do:
        case "toxic":
            attributes = p.get("attributes", {})
            toxiproxy.add_toxic(p["proxy"], p["type"], p.get("stream", "downstream"), **attributes)
            return f"toxic {p['type']} on {p['proxy']} {attributes}"
        case "disable":
            toxiproxy.set_enabled(p["proxy"], False)
            return f"proxy {p['proxy']} disabled"
        case "enable":
            toxiproxy.set_enabled(p["proxy"], True)
            return f"proxy {p['proxy']} enabled"
        case "heal":
            toxiproxy.heal_all()
            return "all proxies enabled, all toxics removed"
        case "stop" | "start" | "kill" | "restart":
            stack.container_action(step.do, p["target"])
            return f"{step.do} {p['target']}"
        case "poison":
            stack.produce_raw(p["topic"], p["payload"])
            return f"one unreadable record sent to {p['topic']}"
        case _:
            raise ValueError(f"unknown action {step.do}")


def cleanup() -> None:
    """Leave the stack healthy whatever the experiment did."""
    toxiproxy.heal_all()
    stack.compose(
        "start", "kafka", "postgres", "payment-postgres", "notification-postgres",
        "order-service", "payment-service", "notification-service",
        check=False,
    )  # fmt: skip
