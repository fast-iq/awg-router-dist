#!/usr/bin/env python3
"""Harness: run luci.awgwatchdog module logic against fixture files.

The module text (paths substituted to fixtures, final `return {...}`
converted to a local binding) is appended to a driver script and executed
with the host ucode build.
"""
import os, subprocess, sys, tempfile

import shutil
UCODE = (os.environ.get('UCODE') or shutil.which('ucode')
         or os.path.expanduser('~/.hermes/cache/scratch/forks/ucode/build/ucode'))
SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   'luci', 'luci.awgwatchdog')
if not os.path.isfile(UCODE):
    print('SKIP: no ucode binary (set $UCODE)')
    raise SystemExit(0)

ws = tempfile.mkdtemp(prefix='wdluci-')

def fix(name, content=None):
    p = os.path.join(ws, name)
    if content is not None:
        with open(p, 'w') as f:
            f.write(content)
    return p

pause = fix('pause')
fix('watchdog', 'VERSION=4.0\n')
fix('bootstate', 'running\n')
fix('log', '\n'.join(f'{1700000000 + i} STATE line{i}' for i in range(100)))
fix('laststate', 'old line\n')
fix('rtt', '\n'.join(f'{1700000000 + i * 60},{20 + i % 5},n/a,n/a,csq={18 + i % 3}'
                     for i in range(1441)))

src = open(SRC).read()
paths = {
    "'/usr/bin/awg-watchdog'": fix('watchdog'),
    "'/tmp/awg-watchdog.pause'": pause,
    "'/etc/awg-watchdog.bootstate'": fix('bootstate'),
    "'/tmp/awg-watchdog.log'": fix('log'),
    "'/etc/awg-watchdog.laststate'": fix('laststate'),
    "'/etc/awg-watchdog.lastincident'": '/nonexistent-a',
    "'/etc/awg-watchdog.reboots'": '/nonexistent-b',
    "'/etc/awg-watchdog.events'": '/nonexistent-c',
    "'/tmp/awg-watchdog.rtt'": fix('rtt'),
}
for a, b in paths.items():
    assert a in src, a
    src = src.replace(a, f"'{b}'")

# shell-side pause paths (inside popen strings) must hit the fixture too
src = src.replace("'touch /tmp/awg-watchdog.pause'", f"'touch {pause}'")
src = src.replace("'rm -f /tmp/awg-watchdog.pause'", f"'rm -f {pause}'")

# conf + discovery commands -> fixtures/stubs
conf = fix('conf', 'TUNNEL_IF="awg1"           # the amneziawg client interface\n'
               'WAN_IF=wwan   # modem\nDIGEST_HOUR="12"\n')
src = src.replace("const CONF_PATH = '/etc/awg-watchdog.conf';",
                  f"const CONF_PATH = '{conf}';")
src = src.replace("const TUNNELS_CMD = 'ubus call network.interface dump 2>/dev/null | jsonfilter -e \\'@.interface[@.proto=\"amneziawg\"].interface\\' 2>/dev/null';",
                  "const TUNNELS_CMD = 'echo awg1; echo awg2';")
src = src.replace("const WANDEV_CMD = 'ip route show default 2>/dev/null | awk \\'$1==\"default\"{print $5; exit}\\'';",
                  "const WANDEV_CMD = 'echo eth1';")
src = src.replace("const WANMAP_CMD = 'ubus call network.interface dump 2>/dev/null | jsonfilter -e \\'@.interface[@.l3_device=\"DEV\"].interface\\' 2>/dev/null';",
                  "const WANMAP_CMD = 'echo wwan';")
src = src.replace("sh('/etc/init.d/awg-watchdog restart >/dev/null 2>&1 &');",
                  "sh('echo restarted >> " + os.path.join(ws, 'restart.log') + "');")

# async report flow: fake collector + relocatable state files
rep_collector = fix('rep-collector',
                    '#!/bin/sh\nsleep 2\necho /tmp/awg-report-test.tgz /cgi-bin/awg-download?f=test.tgz\n')
os.chmod(rep_collector, 0o755)
src = src.replace('/usr/bin/awg-report', rep_collector)
src = src.replace('/tmp/awg-report.out', os.path.join(ws, 'rep.out'))
src = src.replace('/tmp/awg-report.pid', os.path.join(ws, 'rep.pid'))

marker = "return { 'luci.awgwatchdog': methods };"
assert marker in src
src = src.replace(marker, "let MOD = { 'luci.awgwatchdog': methods };")

drive = r'''
let o = MOD['luci.awgwatchdog'];
let st = o.get_status.call({});
print('app=' + st.app + '\n');
print('version=' + st.version + '\n');
print('paused=' + st.paused + '\n');
print('ring_lines=' + length(split(st.ring, '\n')) + '\n');
print('incident=' + st.incident + '\n');
print('reboots=' + st.reboots + '\n');
print('build=' + st.build + '\n');
print('wd_pkg=' + st.wd_pkg + '\n');
let r = o.get_rtt.call({});
let rows = split(trim(r.data), '\n');
print('rtt_rows=' + length(rows) + '\n');
print('rtt_last=' + rows[length(rows) - 1] + '\n');
let p = o.set_pause.call({ args: { pause: true } });
print('pause_set=' + p.paused + '\n');
let p2 = o.set_pause.call({ args: { pause: false } });
print('pause_clr=' + p2.paused + '\n');
let p3 = o.set_pause.call({ args: { pause: 'true' } });
print('pause_str=' + p3.paused + '\n');
let p4 = o.set_pause.call({ args: { pause: '0' } });
print('pause_strclr=' + p4.paused + '\n');
let p5 = o.set_pause.call({ args: {} });
print('pause_noarg_err=' + (p5.error != null) + '\n');
let gc = o.get_config.call({});
print('cfg_tunnel=' + gc.config.tunnel + '\n');
print('cfg_interval=' + gc.config.interval + '\n');
print('det_tunnels=' + join(",", gc.detect.tunnels) + '\n');
print('det_wan=' + join(",", gc.detect.wans) + '\n');
print('det_wandev=' + gc.detect.wan_dev + '\n');
let bad = o.set_config.call({ args: { interval: 'x999' } });
print('bad_ok=' + bad.ok + '\n');
let good = o.set_config.call({ args: { tunnel: 'wg0', interval: '30' } });
print('good_ok=' + good.ok + '\n');
let gc2 = o.get_config.call({});
print('cfg2_tunnel=' + gc2.config.tunnel + '\n');
print('cfg2_interval=' + gc2.config.interval + '\n');
print('cfg2_digest=' + gc2.config.digest_hour + '\n');
let inj = o.set_config.call({ args: { tunnel: 'a;reboot' } });
print('inj_ok=' + inj.ok + '\n');
let rbad = o.set_config.call({ args: { report_key: 'zzzz' } });
print('rkey_bad_ok=' + rbad.ok + '\n');
let rbad2 = o.set_config.call({ args: { report_url: 'ftp://x' } });
print('rurl_bad_ok=' + rbad2.ok + '\n');
let rgood = o.set_config.call({ args: { report_url: 'http://10.0.0.5:51821/notify/report', report_key: 'a23daf03edd853be' } });
print('rurl_ok=' + rgood.ok + '\n');
let gc3 = o.get_config.call({});
print('rurl=' + gc3.config.report_url + '\n');
print('rkey_set=' + gc3.config.report_key_set + '\n');
print('rkey_never_echo=' + (gc3.config.report_key == null) + '\n');
let rempty = o.set_config.call({ args: { report_url: '', report_key: '' } });
print('rempty_ok=' + rempty.ok + '\n');
let gc4 = o.get_config.call({});
print('rurl_kept=' + gc4.config.report_url + '\n');
let s1 = o.run_report.call({});
print('run_started=' + s1.started + '\n');
let s2 = o.run_report.call({});
print('run_dup_running=' + s2.running + '\n');
system('sleep 1', 4000);
let c1 = o.check_report.call({});
print('check_running=' + c1.state + '\n');
system('sleep 2', 5000);
let c2 = o.check_report.call({});
print('check_done=' + c2.state + '\n');
print('check_ok=' + c2.ok + '\n');
print('check_web=' + c2.web + '\n');
print('check_archive=' + c2.archive + '\n');
system("printf 'boom\nAWG_RC=124\n' > @REPOUT@", 5000);
let c3 = o.check_report.call({});
print('check_fail_rc=' + c3.rc + ' ok=' + c3.ok + '\n');
let shape_ok = true;
for (let k, v in o)
	if (typeof(v) != 'object' || typeof(v.call) != 'function')
		shape_ok = false;
print('shape_ok=' + shape_ok + '\n');
'''

drive = drive.replace('@REPOUT@', os.path.join(ws, 'rep.out'))

prog = os.path.join(ws, 'prog.uc')
open(prog, 'w').write(src + drive)

MODDIR = '/usr/lib/ucode' if os.path.isdir('/usr/lib/ucode') else os.path.dirname(UCODE)
r = subprocess.run([UCODE, '-L', MODDIR, prog],
                   capture_output=True, text=True, timeout=30)
print(r.stdout)
if r.returncode:
    print('STDERR:', r.stderr)
    sys.exit(1)

out = r.stdout
assert 'version=4.0' in out
assert 'paused=false' in out
assert 'ring_lines=80' in out
assert 'incident=null' in out
assert 'reboots=null' in out
assert 'rtt_rows=1440' in out, 'ring tail trimmed to 1440'
assert 'rtt_last=1700000000' not in out          # head dropped
assert 'pause_set=true' in out
assert 'pause_clr=false' in out
assert 'pause_str=true' in out, 'string coercion: ubus JSON carries flags as STRING'
assert 'pause_strclr=false' in out
assert 'pause_noarg_err=true' in out, 'missing flag must not mean resume'
assert 'rkey_bad_ok=false' in out, 'non-hex report key must be rejected'
assert 'rurl_bad_ok=false' in out, 'non-http report url must be rejected'
assert 'rurl_ok=true' in out
assert 'rurl=http://10.0.0.5:51821/notify/report' in out
assert 'rkey_set=true' in out
assert 'rkey_never_echo=true' in out, 'report key must never be returned to the browser'
assert 'rurl_kept=http://10.0.0.5:51821/notify/report' in out, 'empty field must keep stored value'
assert 'app=4.0-r1' in out
assert 'cfg_tunnel=awg1' in out
assert 'cfg_interval=null' in out
assert 'det_tunnels=awg1,awg2' in out
assert 'det_wan=wwan' in out
assert 'det_wandev=eth1' in out
assert 'bad_ok=false' in out
assert 'good_ok=true' in out
assert 'cfg2_tunnel=wg0' in out
assert 'cfg2_interval=30' in out
assert 'cfg2_digest=12' in out, 'untouched keys survive rewrite'
assert 'inj_ok=false' in out
assert 'run_started=true' in out
assert 'run_dup_running=true' in out
assert 'check_running=running' in out
assert 'check_done=done' in out
assert 'check_ok=true' in out
assert 'check_web=/cgi-bin/awg-download?f=test.tgz' in out
assert 'check_archive=/tmp/awg-report-test.tgz' in out
assert 'check_fail_rc=124 ok=false' in out
assert 'shape_ok=true' in out, 'rpcd method-dict contract'
print('ALL UCODE MODULE CHECKS PASS')