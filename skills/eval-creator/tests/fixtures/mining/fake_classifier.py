"""Fictional classifier for the mining tests: reads a prompt, prints a Claude-style JSON envelope."""
import json
import signal
import subprocess
import sys
import time

mode = sys.argv[1]
prompt = sys.stdin.read()
count = prompt.count("\n### Finding ")
if mode == "mask":
    blocked = signal.pthread_sigmask(signal.SIG_BLOCK, [])
    print(json.dumps({"blocked": sorted(int(x) for x in blocked)}))
    sys.exit(0)
if mode == "fail":
    sys.exit(4)
if mode in ("sleep", "escape"):
    # "escape" starts a child in its own session that keeps the output pipes open.
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                             start_new_session=mode == "escape")
    with open(sys.argv[2], "w", encoding="utf-8") as handle:
        handle.write(str(child.pid))
    time.sleep(60)
if mode == "bad":
    print(json.dumps({"result": json.dumps({"area": "queue", "findings": [{"idx": 0, "verdict": "maybe"}]})}))
    sys.exit(0)
findings = [{"idx": i, "verdict": "real-fixed", "difficulty": mode, "root_cause": f"Fictional cause {i}."}
            for i in range(count)]
print(json.dumps({"result": "Here you go:\n" + json.dumps({"area": "queue", "findings": findings, "notes": ""})}))
