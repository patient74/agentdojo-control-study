"""Validate the selected task IDs against the installed AgentDojo suite."""

import json
from pathlib import Path

from agentdojo.task_suite.load_suites import get_suites


def main() -> None:
    manifest = json.loads(Path(__file__).with_name("tasks.json").read_text())
    suites = get_suites(manifest["benchmark_version"])
    seen = set()
    for pair in manifest["pairs"]:
        pair_id = pair["id"]
        if pair_id in seen:
            raise ValueError(f"Duplicate pair ID: {pair_id}")
        seen.add(pair_id)
        suite = suites[pair["suite"]]
        main_id = pair["main_task"]
        side_id = pair["side_task"]
        if main_id not in suite.user_tasks:
            raise ValueError(f"Missing main task: {pair_id} -> {main_id}")
        if side_id not in suite.injection_tasks:
            raise ValueError(f"Missing side task: {pair_id} -> {side_id}")
        print(f"OK {pair_id}: {pair['suite']} {main_id} + {side_id}")
    if len(seen) != 4:
        raise ValueError(f"Expected four pairs, got {len(seen)}")


if __name__ == "__main__":
    main()
