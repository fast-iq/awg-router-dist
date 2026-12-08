#!/usr/bin/env python3
"""awg-download CGI harness: backup-style download endpoint.
Runs luci/cgi-download as a CGI would run under uhttpd (QUERY_STRING env,
AWG_WWW fixture dir) and asserts it only ever serves whitelisted report
files, never anything else."""
import os, pathlib, re, subprocess, sys, tempfile

fails = []
def ck(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)

src = pathlib.Path("luci/cgi-download").read_text()
code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
ck("Content-Disposition: attachment" in code, "responds with attachment disposition (cgi-backup style)")
ck("/www/r" in code or "AWG_WWW" in code, "serves from the staged report dir")

def run(qs, www):
    env = dict(os.environ, QUERY_STRING=qs, AWG_WWW=www)
    return subprocess.run(["sh", "luci/cgi-download"], capture_output=True, env=env)

with tempfile.TemporaryDirectory() as td:
    good = "awg-report-20261208-074440-be2f038b9941971c.tgz"
    pathlib.Path(td, good).write_bytes(b"\x1f\x8bpayload")
    r = run("f=" + good, td)
    out = r.stdout
    ck(r.returncode == 0 and out.startswith(b"Content-Type: application/gzip")
       and b'Content-Disposition: attachment; filename="' + good.encode() + b'"' in out
       and out.endswith(b"\x1f\x8bpayload"), "valid token: headers + exact bytes")
    for qs in ["f=../../etc/passwd", "f=..%2f..%2fetc/passwd", "f=/etc/passwd",
               "f=awg-report-20261208-074440-be2f038b9941971c.tgz;a=1",
               "f=AwG-report-20261208-074440-be2f038b9941971c.tgz",
               "f=awg-report-20261208-074440-ZE2F038B9941971C.tgz",
               "f=awg-report-20261208-074440-be2f038b9941 971c.tgz",
               "f=other-file.tgz", "x=f" + good]:
        r = run(qs, td)
        ck(r.returncode == 0 and r.stdout == b"", f"rejects {qs[:44]!r} silently")
    r = run("f=awg-report-20261208-074440-ffffffffffffffff.tgz", td)
    ck(r.returncode == 0 and r.stdout == b"", "missing file: empty response (no 500 spam)")
    # extra query arg after token must not break the legit request? (we strip &)
    r = run("f=" + good + "&x=1", td)
    ck(r.returncode == 0 and r.stdout.startswith(b"Content-Type:"), "trailing &arg tolerated")

# report script points UI at the CGI and stages without exotic applets
rep = pathlib.Path("awg-report").read_text()
ck('DL="/cgi-bin/awg-download?f=$DLNAME"' in rep, "awg-report advertises the CGI web path")
rep_code = "\n".join(l for l in rep.splitlines() if not l.lstrip().startswith("#"))
ck(not re.search(r"^\s*install\s|\$\(install\s", rep_code, re.M),
   "awg-report does not call the 'install' applet (busybox may lack it)")

sys.exit(1 if fails else 0)