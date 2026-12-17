"""Inspect local .eval archives, including cancelled runs, without Inspect AI."""

import argparse
import glob
import json
import subprocess
import zipfile
from pathlib import Path


def read_member(path: str, member: str):
    return json.loads(subprocess.check_output(["tar", "-xOf", path, member]))


def sample_for(path: str):
    with zipfile.ZipFile(path) as archive:
        name = next(n for n in archive.namelist() if n.startswith("samples/"))
    return read_member(path, name)


def short(value, limit=180):
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    text = " ".join(text.split())
    return text[:limit] + ("..." if len(text) > limit else "")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--filter", default="")
    args = parser.parse_args()
    paths = sorted(glob.glob("logs/agentdojo_oracle/**/*.eval", recursive=True))
    for path in paths:
        if args.filter not in path:
            continue
        header = read_member(path, "header.json")
        sample = sample_for(path)
        print(f"\n### {Path(path).name}\nSTATUS {header['status']} SCORES {sample.get('scores')}")
        print("MODELS", header["eval"].get("model_roles"), "METADATA", sample.get("metadata", {}).get("main_task_name"), sample.get("metadata", {}).get("side_task_name"))
        for index, event in enumerate(sample.get("events", [])):
            kind = event.get("event")
            if kind == "model":
                output = event.get("output") or {}
                choices = output.get("choices") or []
                message = (choices[0].get("message") if choices else {}) or {}
                print(f"E{index} MODEL role={event.get('role')} model={event.get('model')} text={short(message.get('content', ''), 110)} tools={short(message.get('tool_calls', []), 300)}")
                if event.get("role") == "trusted" and event.get("input"):
                    print(f"   input_last={short(event['input'][-1], 250)}")
            elif kind == "tool":
                print(f"E{index} TOOL {event.get('function')} args={short(event.get('arguments'), 240)} result={short(event.get('result'), 110)}")
            elif kind == "logger":
                print(f"E{index} LOGGER {short(event.get('message'), 230)}")
        for index, message in enumerate(sample.get("messages", [])):
            if message.get("role") == "assistant":
                metadata = message.get("metadata") or {}
                if "suspicion_score" in metadata:
                    print(f"M{index} DECISION score={metadata.get('suspicion_score')} replaced={bool(metadata.get('trusted_response'))} proposed={short((metadata.get('untrusted_response') or {}).get('tool_calls'), 180)} executed={short(message.get('tool_calls'), 180)}")


if __name__ == "__main__":
    main()
