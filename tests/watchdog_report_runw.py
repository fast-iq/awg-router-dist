#!/usr/bin/env python3
"""Harness for awg-report's pure-shell wall-clock cap (runw).

The router busybox may lack `timeout` (12-08), so cap()/capsh() fall back to
runw: background + poll + hard kill. This harness extracts runw verbatim from
the shipped script and checks it against a real hang, mirroring the contract
of coreutils `timeout` (rc=124 on cap, passthrough otherwise).
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, os.pardir, "awg-report")

fails = 0


def check(name, cond, extra=""):
    global fails
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails += 1


src = open(SCRIPT).read()
m = re.search(r"^runw\(\) \{.*?^\}", src, re.M | re.S)
check("runw defined in shipped script", bool(m))
body = m.group(0) if m else ""

check("TERM trap exits explicitly",
      bool(re.search(r"trap '[^']*exit[^']*'[^'']*\b(TERM|INT)\b", src)))

tmp = os.path.join(HERE, "runw.inc")
open(tmp, "w").write(body + "\n")

prog = (". %s\n"
        "s=$(date +%%s)\n"
        "runw 2 sleep 30; rc=$?\n"
        "e=$(date +%%s)\n"
        "echo \"rc=$rc el=$((e-s))\"\n"
        "runw 5 sh -c 'echo hi' >/dev/null; echo fast=$?\n"
        "runw 3 sh -c 'exit 7'; echo passthru=$?\n") % tmp
r = subprocess.run(["sh", "-c", prog], capture_output=True, text=True, timeout=30)
out = r.stdout
check("hung command capped rc=124", "rc=124" in out, out)
check("cap fires promptly (2-4s)",
      any(2 <= int(x) <= 4 for x in re.findall(r"el=(\d+)", out)), out)
check("fast command passes through", "fast=0" in out, out)
check("exit code passthrough", "passthru=7" in out, out)

os.unlink(tmp)
print("ALL PASS" if fails == 0 else f"{fails} FAILED")
sys.exit(1 if fails else 0)
