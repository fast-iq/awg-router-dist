#!/usr/bin/env python3
"""Harness for awg-report secret redaction.

Runs the redaction command EXACTLY as shipped in awg-report against fixture
lines covering every secret format. Historically (12-08) the shipped sed used
GNU-only \\x27 which busybox sed does not understand, so uci-style
private_key='***' escaped the archive UNREDACTED. Also asserts no GNU-only
\\xNN escapes remain in the script.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, os.pardir, "awg-report")

fails = 0


def check(name, cond, extra=""):
    global fails
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails += 1


src = open(SCRIPT).read()

check("no GNU-only \\xNN escapes in script",
      not re.search(r"\\x[0-9a-fA-F]{2}", src))

# extract the shipped redaction command (from `sed -i` up to the file glob)
m = re.search(r"^sed -i .*?\"?\$OUTDIR\"?/\*\.txt[^\n]*$", src, re.M | re.S)
check("redaction command extractable", bool(m))
cmd_tpl = m.group(0) if m else ""

FIXTURES = [
    # (line, secret-substring that must NOT survive)
    ("network.awg1.private_key='AOPJtx6X5Z0mK4rN8sQwE2yU7bH1cD3fG5jL9nP6aR8='",
     "AOPJtx6X5Z0mK4rN8sQwE2yU7bH1cD3fG5jL9nP6aR8="),
    ('option private_key "kKgG8mT2vX9pL4qW7zB1nJ6dR3sF5hY0cA8eU2iO4kQ="',
     "kKgG8mT2vX9pL4qW7zB1nJ6dR3sF5hY0cA8eU2iO4kQ="),
    ("option preshared_key QG5tW8yZ2xC6vB9nM4kL7jH3fD1sA0eU5iO9pR2tY4w=",
     "QG5tW8yZ2xC6vB9nM4kL7jH3fD1sA0eU5iO9pR2tY4w="),
    ("option awg_i1 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='",
     "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="),
    ("interface: <b 0x0123456789abcdef0123456789abcdef0123456789abcdef>",
     "0x0123456789abcdef0123456789abcdef"),
    ("notify 123456789:AA-bbCcDdEeFfGgHhIiJjKkLlMmNnOoPpQq done",
     "AA-bbCcDdEeFfGgHhIiJjKkLlMmNnOoPpQq"),
]

with tempfile.TemporaryDirectory() as td:
    lines = "\n".join(l for l, _ in FIXTURES) + "\n"
    open(os.path.join(td, "sec.txt"), "w").write(lines)
    cmd = cmd_tpl.replace('"$OUTDIR"', td).replace("$OUTDIR", td)
    r = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True)
    check("redaction command runs (rc=0)", r.returncode == 0, r.stderr[:200])
    out = open(os.path.join(td, "sec.txt")).read()
    for i, (_, secret) in enumerate(FIXTURES):
        check(f"secret #{i+1} redacted", secret not in out, secret[:12] + " survived")
    check("uci single-quote form replaced with marker",
          "private_key=[REDACTED]" in out, out)

print("ALL PASS" if fails == 0 else f"{fails} FAILED")
sys.exit(1 if fails else 0)
