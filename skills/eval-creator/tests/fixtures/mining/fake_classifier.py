"""Fictional classifier for the mining tests: reads a prompt, prints a Claude-style JSON envelope."""
import json
import sys

mode = sys.argv[1]
prompt = sys.stdin.read()
count = prompt.count("\n### Finding ")
if mode == "fail":
    sys.exit(4)
if mode == "bad":
    print(json.dumps({"result": json.dumps({"area": "queue", "findings": [{"idx": 0, "verdict": "maybe"}]})}))
    sys.exit(0)
findings = [{"idx": i, "verdict": "real-fixed", "difficulty": mode, "root_cause": f"Fictional cause {i}."}
            for i in range(count)]
print(json.dumps({"result": "Here you go:\n" + json.dumps({"area": "queue", "findings": findings, "notes": ""})}))
