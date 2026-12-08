#!/usr/bin/env python3
"""End-to-end contract test for awg-notify-file (runs in CI).

The report pipeline is two scripts glued by stdout: awg-report prints
"<tar> [download-url]" as its last line, awg-notify-file feeds it to
[ -f ] and uploads. r15 broke that glue (treated the whole line as a
path: every incident delivery died with "report build failed"). This
harness runs the REAL awg-notify-file with a fake awg-report and a fake
curl on PATH, and asserts the archive actually gets POSTed.
"""
import os
import re
import sys
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORK = "/tmp/awgwd-notify-e2e"
failures = []

def ok(cond, name, extra=""):
    print(("PASS" if cond else "FAIL") + " " + name + ("" if cond else " :: " + str(extra)))
    if not cond:
        failures.append(name)

script = open(os.path.join(ROOT, "awg-notify-file")).read()
script = script.replace("/usr/bin/awg-report", WORK + "/awg-report")
script = re.sub(r"CONF=/etc/awg-watchdog.conf", "CONF=" + WORK + "/conf", script)
ok("CONF=/etc/awg-watchdog.conf" not in script, "harness path substitution complete")

os.makedirs(WORK + "/bin", exist_ok=True)
with open(WORK + "/conf", "w") as f:
    f.write('REPORT_URL="http://127.0.0.1:1/notify/report"\n')
    f.write('REPORT_KEY="testkey"\n')
with open(WORK + "/awg-report", "w") as f:
    f.write("#!/bin/sh\n")
    f.write("TAR=" + WORK + "/awg-report-20260101-000000-deadbeef.tgz\n")
    f.write(': > "$TAR"\n')
    f.write('echo "$TAR /cgi-bin/awg-download?f=awg-report-20260101-000000-deadbeef.tgz"\n')
with open(WORK + "/bin/curl", "w") as f:
    f.write("#!/bin/sh\n")
    f.write("echo \"$*\" > " + WORK + "/curl.args\n")
    f.write("echo ok\n")
os.chmod(WORK + "/awg-report", 0o755)
os.chmod(WORK + "/bin/curl", 0o755)
open(WORK + "/notify.sh", "w").write(script)

env = dict(os.environ, PATH=WORK + "/bin:" + os.environ["PATH"])
r = subprocess.run(["sh", WORK + "/notify.sh", "ci-test"], env=env,
                   capture_output=True, text=True, timeout=90)
ok(r.returncode == 0, "notify exits 0", (r.returncode, r.stderr[:200]))
ok("report build failed" not in r.stderr,
   "two-field last line parses (the r15 bug)", r.stderr[:200])
args = open(WORK + "/curl.args").read() if os.path.isfile(WORK + "/curl.args") else ""
ok("awg-report-20260101-000000-deadbeef.tgz" in args,
   "upload POSTs the tar by real path")
ok("key=testkey" in args and "notify/report" in args,
   "upload URL carries endpoint + key")

print("ALL PASS" if not failures else "FAILURES: %s" % failures)
sys.exit(1 if failures else 0)
