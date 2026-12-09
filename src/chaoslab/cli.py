"""Command line: chaoslab up | down | list | run NAME... | report."""

from __future__ import annotations

import argparse
import json
import sys

from chaoslab import experiment as experiments
from chaoslab import report, runner, stack
from chaoslab.stack import ROOT

RESULTS = ROOT / "results"


def pick(names: list[str]) -> list[experiments.Experiment]:
    available = {e.name: e for e in experiments.load_all()}
    unknown = [n for n in names if n not in available]
    if unknown:
        sys.exit(f"unknown experiment(s): {', '.join(unknown)}. Try `chaoslab list`.")
    return [available[n] for n in names] if names else list(available.values())


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="chaoslab", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("up", help="build and start the stack")
    sub.add_parser("down", help="stop the stack and delete its data")
    sub.add_parser("list", help="list the experiments")
    run_cmd = sub.add_parser("run", help="run experiments (all of them when no name is given)")
    run_cmd.add_argument("names", nargs="*")
    run_cmd.add_argument(
        "--strict", action="store_true", help="exit with status 1 if any hypothesis is rejected"
    )
    sub.add_parser("report", help="build docs/index.html from results/*.json")
    args = parser.parse_args(argv)

    match args.command:
        case "up":
            stack.compose("up", "-d", "--build", "--wait", timeout=1800)
        case "down":
            stack.compose("down", "-v")
        case "list":
            for item in experiments.load_all():
                print(f"{item.name:28} {item.title}")
        case "run":
            RESULTS.mkdir(exist_ok=True)
            rejected = []
            for item in pick(args.names):
                result = runner.run(item)
                (RESULTS / f"{item.name}.json").write_text(json.dumps(result, indent=1) + "\n")
                if result["verdict"] == "rejected":
                    rejected.append(item.name)
            report.build(RESULTS, ROOT / "docs" / "index.html")
            if args.strict and rejected:
                sys.exit(f"hypothesis rejected: {', '.join(rejected)}")
        case "report":
            report.build(RESULTS, ROOT / "docs" / "index.html")


if __name__ == "__main__":
    main()
