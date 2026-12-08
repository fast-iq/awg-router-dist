#!/usr/bin/env python3
"""awg-report download-token harness: the shipped DLTOKEN pipeline must
produce exactly 16 hex chars (no spaces!). Regression: 2026-12-08 the name
`...-be2f...1c%20%20%20...%20.tgz` -> uhttpd 403 (hexdump short-line padding).
Checks the final DLNAME shape too."""
import re, subprocess, sys, pathlib

src = pathlib.Path("awg-report").read_text()
fails = []

def ck(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)

m = re.search(r"DLTOKEN=\$\((.+?)\)\n", src)
ck(bool(m), "DLTOKEN pipeline present")
assert m
pipe = m.group(1)
ck("hexdump" not in pipe, "token pipeline avoids hexdump (space padding trap)")
samples = set()
ok = True
for _ in range(20):
    out = subprocess.run(["sh", "-c", f"v=$({pipe}); printf '%s' \"$v\""],
                         capture_output=True, text=True).stdout
    samples.add(out)
    if not re.fullmatch(r"[0-9a-f]{16}", out):
        ck(False, f"token is 16 pure hex (got {out!r})")
        ok = False
        break
if ok:
    ck(True, "token is 16 pure hex across 20 samples")
    ck(len(samples) >= 18, "tokens are random")

name = "awg-report-20261208-074440-%s.tgz" % sorted(samples)[0]
ck(re.fullmatch(r"awg-report-[0-9]{8}-[0-9]{6}-[0-9a-f$]{1,20}\.tgz", name)
   and " " not in name, "DLNAME has no whitespace, strict shape")

guard = re.search(r"case \"\$DLTOKEN\" in(.*?\nesac)", src, re.S)
ck(bool(guard) and '""' in guard.group(1) and "$$" in guard.group(1),
   "guard falls back to PID for empty/dirty token")

# regression ban: no hexdump invocation outside comments
code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
ck(not re.search(r"hexdump -e", code), "no 'hexdump -e' command left in script")

sys.exit(1 if fails else 0)
