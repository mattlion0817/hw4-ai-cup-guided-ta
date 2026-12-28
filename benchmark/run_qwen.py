"""Run a dated, post-contest benchmark using the real local Qwen."""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from tutor import Tutor, append_event, now, status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--condition", choices=("guided", "direct"), default="guided")
    parser.add_argument("--temperature-run", type=int, default=42, help="Generation seed")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("The log already exists. Choose a new name to preserve it.")
    if not status():
        parser.error("Start the local Qwen checkpoint first.")
    tutor = Tutor()
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    append_event(args.output, {"event": "benchmark", "purpose": "post_contest_case_replay",
                              "condition": args.condition, "input_author": "coursework case design",
                              "started_at": now(), "case_count": len(cases)}, create=True)
    for case in cases:
        result = tutor.reply(case["stage"], 1, case["question"], case["idea"],
                             comparison=args.condition == "direct", seed=args.temperature_run)
        append_event(args.output, {
            "event": "answer", "id": case["id"], "stage": case["stage"], "tier": 1,
            "question": case["question"], "idea": case["idea"],
            "expected_source": case["expected_source"], **result,
        })
        print(case["id"], result["guard"], [source["id"] for source in result["sources"]], flush=True)


if __name__ == "__main__":
    main()
