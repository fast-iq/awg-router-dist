#!/usr/bin/env python3
"""Static + cross-file checks for the AWG router distribution.

Gates the feed pipeline: LuCI menu.d / rpcd acl.d JSON schema (the class of
bug where an action used key "view" instead of "path" shipped to prod and the
dispatcher requested /view/.js), method cross-references between the ucode
rpcd module, the JS page and the ACL file, syntax checks for shell/ucode/JS,
owfeed.yml <-> tree consistency and (with --live) published-feed sanity.

Run from the repo root:  python3 scripts/feedtest.py [--pkgroot DIR] [--live]
Exit 0 = all good.  No third-party deps.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = 0


def check(name, ok, detail=""):
    global CHECKS
    CHECKS += 1
    print(("PASS " if ok else "FAIL ") + name + ((" — " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def jload(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------- menu.d (LuCI dispatcher schema) ----------------
MENU_KEYS = {"title", "description", "order", "depends", "action", "auth", "cors",
             "css", "wildcard", "firstchild_ineligible", "setuser", "setgroup"}
ACTION_KEYS = {
    "view": ({"type", "path"}, {"path"}),
    "call": ({"type", "module", "function", "parameters"}, {"module", "function"}),
    "template": ({"type", "path"}, {"path"}),
    "cbi": ({"type", "path", "config"}, {"path", "config"}),
    "form": ({"type", "path"}, {"path"}),
    "firstchild": ({"type"}, set()),
    "alias": ({"type", "path"}, {"path"}),
    "rewrite": ({"type", "path", "remove"}, {"path"}),
}
DEPENDS_KEYS = {"uci", "uacl", "acl", "fs"}
MENU_ACLS = set()


def validate_menu(path, view_roots):
    try:
        data = jload(path)
    except Exception as e:  # noqa: BLE001
        return check(f"menu {path}: parses", False, str(e))
    check(f"menu {path}: parses", True)
    for node, spec in data.items():
        if not re.match(r"^admin(/[a-zA-Z0-9_.\-]+)+$", node):
            check(f"menu {path}: node '{node}' path shape", False)
        if not isinstance(spec, dict):
            check(f"menu {path}: node '{node}' is object", False)
            continue
        bad = set(spec) - MENU_KEYS
        check(f"menu {path}: node '{node}' keys known", not bad, f"unknown {bad}")
        if "order" in spec:
            check(f"menu {path}: node '{node}' order is int", isinstance(spec["order"], int))
        dep = spec.get("depends", {})
        if dep:
            bad = set(dep) - DEPENDS_KEYS
            check(f"menu {path}: node '{node}' depends keys known", not bad, f"unknown {bad}")
            for g in dep.get("acl", []):
                if isinstance(g, str):
                    MENU_ACLS.add(g)
        act = spec.get("action")
        if act is None:
            continue  # container node
        atype = act.get("type") if isinstance(act, dict) else None
        if atype not in ACTION_KEYS:
            check(f"menu {path}: node '{node}' action.type valid", False, f"got {atype!r}")
            continue
        allowed, required = ACTION_KEYS[atype]
        bad = set(act) - allowed
        # the exact bug this file exists for: unknown keys are silently ignored
        # by the dispatcher -> broken route at runtime
        check(f"menu {path}: node '{node}' action[{atype}] keys known", not bad,
              f"unknown {bad} (dispatcher ignores them!)")
        miss = {k for k in required if not act.get(k)}
        check(f"menu {path}: node '{node}' action[{atype}] required keys", not miss, f"missing {miss}")
        if atype == "view" and act.get("path"):
            rel = os.path.join("view", act["path"] + ".js")
            hits = [r for r in view_roots if os.path.isfile(os.path.join(r, rel))]
            check(f"menu {path}: view '{act['path']}' JS exists", bool(hits),
                  f"looked in {view_roots}")
        if atype == "call":
            MODULE_CALLS.add((act["module"], act["function"]))


MODULE_CALLS = set()


# ---------------- rpcd acl.d ----------------
ACL_TOP = {"description", "groups", "users", "data", "read", "write", "ro", "rw"}
ACL_SUB = {"ubus", "uci", "file", "rpcd", "login", "menu"}
ACL_METHODS = {}  # "luci.awgwatchdog" -> set(methods)


def validate_acl(path):
    try:
        data = jload(path)
    except Exception as e:  # noqa: BLE001
        return check(f"acl {path}: parses", False, str(e))
    check(f"acl {path}: parses", True)
    for gid, spec in data.items():
        bad = set(spec) - ACL_TOP
        check(f"acl {gid}: top keys known", not bad, f"unknown {bad}")
        for k in ("groups", "users"):
            if k in spec:
                check(f"acl {gid}: {k} list[str]",
                      isinstance(spec[k], list) and all(isinstance(x, str) for x in spec[k]))
        for side in ("read", "write", "ro", "rw"):
            if side not in spec:
                continue
            sub = spec[side]
            if not isinstance(sub, dict):
                check(f"acl {gid}: {side} object", False, "legacy string-list form not used here")
                continue
            bad = set(sub) - ACL_SUB
            check(f"acl {gid}: {side} keys known", not bad, f"unknown {bad}")
            for svc, methods in sub.get("ubus", {}).items():
                if isinstance(methods, list):
                    ACL_METHODS.setdefault(svc, set()).update(methods)
        for side in ("ro", "rw"):
            pass  # covered above    # ---------------- ucode portability gates ----------------
    _um = os.path.join(ROOT if "ROOT" in dir() else ".", "luci", "luci.awgwatchdog")
    if os.path.isfile(_um):
        _u = open(_um).read()
        _u_code = "\n".join(l for l in _u.splitlines() if not l.lstrip().startswith(("//", "/*", "*")))
        _three = [l.strip()[:60] for l in _u_code.splitlines()
                  if __import__("re").search(r"index\([^()]*,[^()]*,[^()]*\)", l)]
        check("ucode: no 3-arg index(s,c,start) (router ucode returns null)",
              not _three, "; ".join(_three[:2]))




# ---------------- ucode rpcd module ↔ acl ↔ JS ----------------
def ucode_methods(path):
    src = open(path, encoding="utf-8").read()
    m = re.search(r"const methods = \{(.*?)\n\};", src, re.S)
    if not m:
        return set()
    keys = set(re.findall(r"^\t(\w+): \{", m.group(1), re.M))
    calls = len(re.findall(r"^\t\tcall: function", m.group(1), re.M))
    if keys and calls != len(keys):
        check("ucode: rpcd dict-shape (every method has call:)", False,
              f"{calls} call: for {len(keys)} methods")
    else:
        check("ucode: rpcd dict-shape (every method has call:)", True)
    return keys


def js_rpc_calls(path):
    src = open(path, encoding="utf-8").read()
    # rpc.declare({ object: 'luci.awgwatchdog', method: 'get_status', ... })
    return {(svc, meth) for svc, meth in re.findall(
        r"object:\s*'([\w.]+)',\s*\n?\s*method:\s*'(\w+)'", src)}


# ---------------- syntax gates ----------------
def sh_syntax(path):
    r = subprocess.run(["sh", "-n", path], capture_output=True, text=True)
    check(f"sh -n {os.path.basename(path)}", r.returncode == 0, r.stderr.strip()[:200])


def js_syntax(path):
    r = subprocess.run(["node", "--check", path], capture_output=True, text=True)
    check(f"node --check {os.path.basename(path)}", r.returncode == 0, r.stderr.strip()[:300])


def find_ucode():
    for cand in (os.environ.get("UCODE"), shutil_which("ucode"),
                 os.path.expanduser("~/.hermes/cache/scratch/forks/ucode/build/ucode")):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def shutil_which(name):
    import shutil
    return shutil.which(name)


STUB_MODULES = {
    "fs.uc": ("const readfile = () => null;\nconst writefile = () => true;\n"
              "const popen = () => null;\nexport { readfile, writefile, popen };\n"),
    "uci.uc": ("const cursor = { get_all: () => ({}), get: () => null,"
               " set: () => true, commit: () => true };\nexport { cursor };\n"),
}


def ucode_compile(path, ucode, stubdir):
    r = subprocess.run([ucode, "-c", "-L", stubdir, "-o", os.devnull, path],
                       capture_output=True, text=True)
    check(f"ucode -c {os.path.basename(path)}", r.returncode == 0, r.stderr.strip()[:300])


# ---------------- owfeed.yml <-> tree ----------------
def owfeed_entries():
    """Parse the tiny fixed-shape mkpkg list from owfeed.yml without yaml."""
    entries, cur = [], None
    for line in open(os.path.join(ROOT, "owfeed.yml"), encoding="utf-8"):
        m = re.match(r"\s*- name: (\S+)", line)
        if m:
            cur = {"name": m.group(1)}
            entries.append(cur)
            continue
        if cur is None:
            continue
        m = re.match(r"\s+(version|files|post-install): (\S+)", line)
        if m:
            cur[m.group(1)] = m.group(2)
        m = re.match(r"\s+conffiles:", line)
        if m:
            cur["conffiles"] = []
            continue
        m = re.match(r"\s+- (/\S+)", line)
        if m and "conffiles" in cur:
            cur["conffiles"].append(m.group(1))
    return entries


def validate_owfeed(root):
    entries = owfeed_entries()
    check("owfeed.yml: entries parsed", len(entries) >= 4, f"got {len(entries)}")
    for e in entries:
        ver = e.get("version", "")
        check(f"owfeed {e['name']}: version 'x.y-rN'",
              bool(re.match(r"^\d+(\.\d+)*-r\d+$", ver)), ver)
        files = e.get("files", "")
        d = os.path.normpath(os.path.join(ROOT, files))
        if files.startswith("./pkgroot") and not os.path.isdir(d):
            print(f"SKIP owfeed {e['name']}: files dir (pkgroot not assembled yet; "
                  "checked in the --pkgroot gate)")
        else:
            check(f"owfeed {e['name']}: files dir exists", os.path.isdir(d), d)
        if "post-install" in e:
            s = os.path.normpath(os.path.join(ROOT, e["post-install"]))
            check(f"owfeed {e['name']}: post-install exists", os.path.isfile(s), s)
            if os.path.isfile(s):
                sh_syntax(s)
                if e["name"].startswith("luci-app-"):
                    # LuCI serves view JS from /tmp/luci-modulecache: an
                    # upgrade without clearing it leaves the OLD page live
                    # (learned 12-08, async report r3 "nothing changed")
                    body = open(s).read()
                    check(f"owfeed {e['name']}: post-install clears LuCI JS/index cache",
                          "luci-modulecache" in body, s)
        for c in e.get("conffiles", []):
            pkgdir = os.path.join(root, e["name"]) if root else None
            if pkgdir and os.path.isdir(pkgdir):
                check(f"owfeed {e['name']}: conffile {c} in pkgroot",
                      os.path.isfile(os.path.join(pkgdir, c.lstrip("/"))))
        if e["name"] == "awg-watchdog" and root:
            wd = os.path.join(root, "awg-watchdog", "usr", "bin", "awg-watchdog")
            if os.path.isfile(wd):
                vs = re.search(r'^VERSION="?([\d.]+)', open(wd).read(), re.M)
                check("watchdog: script VERSION matches pkg version prefix",
                      vs and ver.startswith(vs.group(1)),
                      f"script {vs and vs.group(1)} vs pkg {ver}")
    return entries


# ---------------- live feed ----------------
FEED = "https://fast-iq.github.io/awg-router-dist"
STRICT_BUMP = False
# paths whose content actually lands inside published packages
SHIPPED = ("luci/", "vendor/", "owfeed.yml", "assemble.sh", "owfeed.lock",
           "scripts/watchdog-post-install.sh", "scripts/luci-post-install.sh",
           "awg-watchdog", "awg-watchdog.conf", "awg-watchdog-initd",
           "awg-report", "awg-notify-file")


OWNED = {
    "awg-watchdog": ["awg-watchdog", "awg-watchdog.conf", "awg-watchdog-initd",
                     "awg-report", "awg-notify-file", "scripts/watchdog-post-install.sh"],
    "luci-app-awg-watchdog": ["luci/menu.json", "luci/acl.json", "luci/awgwatchdog.js",
                              "luci/luci.awgwatchdog", "scripts/luci-post-install.sh"],
    "luci-proto-amneziawg": ["luci/amneziawg.js", "luci/luci.amneziawg"],
    "luci-lib-uqr": ["vendor/luci-lib-uqr/"],
    "luci-i18n-amneziawg-ru": ["vendor/luci-i18n-amneziawg-ru/"],
}
DIFF_UNKNOWN = False


def changed_shipped_files():
    """Packaged files touched in the diff range (None = range unavailable)."""
    global DIFF_UNKNOWN
    import subprocess
    rng = os.environ.get("AWG_DIFF_RANGE") or "HEAD~1..HEAD"
    r = subprocess.run(["git", "-C", ROOT, "diff", "--name-only", rng],
                       capture_output=True, text=True)
    if r.returncode != 0:
        DIFF_UNKNOWN = True
        print("NOTE: no diff range available; bump check strict for all packages")
        return None
    hits = [f for f in r.stdout.split() if f.startswith(SHIPPED)]
    if hits:
        print("diff touched packaged files:", ", ".join(hits[:6]))
    return hits


def pkg_requires_bump(name, hits):
    if hits is None:
        return True
    return any(f.startswith(tuple(OWNED.get(name, []))) for f in hits)


def live_check(entries):
    hits = changed_shipped_files() if STRICT_BUMP else []
    try:
        with urllib.request.urlopen(FEED + "/awg.pem", timeout=15) as r:
            check("live: awg.pem served", r.status == 200)
        with urllib.request.urlopen(FEED + "/releases/25.12/aarch64_generic/index.json", timeout=15) as r:
            pub = {p["name"]: p["version"] for p in json.load(r)["packages"]}
        check("live: aarch64_generic index.json served", True)
        for e in entries:
            if e["name"] in pub:
                def key(v):
                    m = re.match(r"([\d.]+)(?:-r(\d+))?", v)
                    return tuple(int(x) for x in m.group(1).split(".")) + (int(m.group(2) or 0),)
                if STRICT_BUMP and pkg_requires_bump(e["name"], hits):
                    check(f"live: {e['name']} bump {pub[e['name']]} -> {e['version']} strictly newer",
                          key(pub[e["name"]]) < key(e["version"]),
                          "version not bumped since the published feed")
                else:
                    check(f"live: {e['name']} {pub[e['name']]} <= to-be {e['version']}",
                          key(pub[e["name"]]) <= key(e["version"]),
                          "forgot to bump the version?")
    except Exception as e:  # noqa: BLE001
        check("live: feed reachable", False, str(e))


# ---------------- hygiene ----------------
def hygiene(root):
    skip = (".git", "vendor", "dist", "out", "apk", "pkgroot", "tests")
    trap = re.compile(r":\*\*\*|-----BEGIN [A-Z ]*PRIVATE KEY|ghp_[A-Za-z0-9]{36}|github_pat_|\bTODO\b|FIXME")
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            if fn.endswith((".js", ".sh")) or fn in ("awg-watchdog", "awg-report",
                                                     "awg-notify-file", "awg-watchdog-initd",
                                                     "luci.awgwatchdog", "luci.amneziawg"):
                try:
                    txt = open(p, encoding="utf-8").read()
                except (UnicodeDecodeError, OSError):
                    continue
                m = trap.search(txt)
                check(f"hygiene {os.path.relpath(p, root)}: no write-trap/secret/TODO",
                      not m, f"found {m.group(0) if m else ''}")
    if os.path.isdir(root):
        for p in ("install.sh", "git-mode.sh", "awg-watchdog", "awg-report",
                  "awg-notify-file", "awg-watchdog-initd"):
            f = os.path.join(root, p)
            if os.path.isfile(f):
                sh_syntax(f)


# ---------------- executable bits (apk preserves modes; learned 12-07) ----
def exec_bits():
    need = ["awg-watchdog", "awg-report", "awg-notify-file", "awg-watchdog-initd",
            "assemble.sh", "install.sh", "git-mode.sh"]
    for f in need:
        p = os.path.join(ROOT, f)
        if os.path.isfile(p):
            check(f"exec bit {f}", os.access(p, os.X_OK),
                  "not executable -> apk would install it 644 (init.d 'Permission denied')")
    if pkgroot_dir:
        for sub in ("usr/bin", "etc/init.d"):
            base = os.path.join(pkgroot_dir, "awg-watchdog", sub)
            if os.path.isdir(base):
                for f in sorted(os.listdir(base)):
                    check(f"exec bit pkgroot {sub}/{f}",
                          os.access(os.path.join(base, f), os.X_OK))


pkgroot_dir = None


def main():
    args = sys.argv[1:]
    pkgroot = None
    if "--pkgroot" in args:
        pkgroot = args[args.index("--pkgroot") + 1]
    global pkgroot_dir
    pkgroot_dir = pkgroot
    entries = validate_owfeed(pkgroot)
    hygiene(ROOT)
    exec_bits()

    # view roots: assembled pkgroots + repo luci/ special mapping
    view_roots = []
    if pkgroot:
        for pkg in sorted(os.listdir(pkgroot)):
            vr = os.path.join(pkgroot, pkg, "www", "luci-static", "resources")
            if os.path.isdir(vr):
                view_roots.append(vr)
    menu_files, acl_files = [], []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in (".git", "vendor", "dist", "out", "pkgroot")]
        for fn in filenames:
            if not fn.endswith(".json"):
                continue
            p = os.path.join(dirpath, fn)
            try:
                d = jload(p)
            except Exception:  # noqa: BLE001
                continue
            vals = [v for v in d.values() if isinstance(v, dict)]
            if vals and any("action" in v or v.get("title") for v in vals) and "luci/" in p.replace(os.sep, "/"):
                menu_files.append(p)
            if "luci/" in p.replace(os.sep, "/") and vals and all(
                    set(v) & ACL_TOP for v in vals if v):
                acl_files.append(p)
    # luci/ known mapping for view existence when pkgroot not assembled
    if not view_roots:
        synth = os.path.join(ROOT, "luci", ".viewroot")
        os.makedirs(synth, exist_ok=True)
        # menu view 'status/awgwatchdog' ships as luci/awgwatchdog.js -> map by basename
        src = os.path.join(ROOT, "luci", "awgwatchdog.js")
        dst = os.path.join(synth, "view", "status")
        os.makedirs(dst, exist_ok=True)
        if os.path.isfile(src) and not os.path.exists(os.path.join(dst, "awgwatchdog.js")):
            os.link(src, os.path.join(dst, "awgwatchdog.js"))
        view_roots.append(synth)

    for p in menu_files:
        validate_menu(p, view_roots)
    for p in acl_files:
        validate_acl(p)
    for gid in MENU_ACLS:
        granted = any(gid in jload(p) for p in acl_files)
        check(f"menu acl group '{gid}' defined in some acl.d", granted)

    ucode_mod = os.path.join(ROOT, "luci", "luci.awgwatchdog")
    js_page = os.path.join(ROOT, "luci", "awgwatchdog.js")
    if os.path.isfile(ucode_mod):
        meths = ucode_methods(ucode_mod)
        check("ucode: methods block parsed", len(meths) >= 4, f"{sorted(meths)}")
        declared = ACL_METHODS.get("luci.awgwatchdog", set())
        check("acl grants exactly the ucode methods", meths == declared,
              f"ucode-only {sorted(meths - declared)} acl-only {sorted(declared - meths)}")
        ucode_bin = find_ucode()
        if ucode_bin:
            import tempfile
            sdir = tempfile.mkdtemp(prefix="ucode-stub-")
            for name, body in STUB_MODULES.items():
                open(os.path.join(sdir, name), "w").write(body)
            ucode_compile(ucode_mod, ucode_bin, sdir)
            ucode_compile(os.path.join(ROOT, "luci", "luci.amneziawg"), ucode_bin, sdir)
        else:
            print("SKIP ucode syntax (no ucode binary; set $UCODE)")
    # `timeout` is not guaranteed in OpenWrt busybox builds; shipped scripts
    # must detect it and degrade (12-08: report was 100% rc=127 stubs)
    rpt = os.path.join(ROOT, "awg-report")
    if os.path.isfile(rpt):
        rsrc = open(rpt).read()
        import re as _re2
        bare = _re2.findall(r"^[ \t]*timeout [0-9]", rsrc, _re2.M)
        check("awg-report: no bare `timeout` calls (busybox may lack it)",
              not bare, f"{len(bare)} bare calls")
        if "timeout" in rsrc:
            check("awg-report: TIMEOUT_BIN detection present",
                  "TIMEOUT_BIN=" in rsrc and "command -v timeout" in rsrc)
        check("awg-report: pure-shell runw fallback defined",
              "runw() {" in rsrc and "runw 15" in rsrc and "runw 20 sh -c" in rsrc)
        # a TERM/INT trap without `exit` swallows the budget alarm (12-08:
        # collector ignored the 110s budget and the UI timed out at 4 min)
        # minimal busybox builds lack even the `hostname` applet (12-08):
        # shipped scripts must read /proc/sys/kernel/hostname instead
        import re as _re3
        check("awg-report: no bare `hostname` command (applet may be absent)",
              not _re3.search(r"\$\((?![^)]*\/)hostname\b|(?<![\w/])hostname[ \t;|&]", rsrc),
              "use cat /proc/sys/kernel/hostname")
        for _m in _re2.finditer(r"trap '([^']*)'[^\n]*\b(TERM|INT)\b", rsrc):
            check("awg-report: signal trap exits explicitly",
                  "exit" in _m.group(1), f"trap handler: {_m.group(1)[:40]}")

    if os.path.isfile(js_page):
        js_syntax(js_page)
        calls = js_rpc_calls(js_page)
        check("JS: RPC calls parsed", len(calls) >= 5, f"{len(calls)}")
        declared = ACL_METHODS.get("luci.awgwatchdog", set())
        bad = {m for s, m in calls if s == "luci.awgwatchdog" and m not in declared}
        check("JS: every rpcd call is acl-granted", not bad, f"{sorted(bad)}")
        # ui.createHandlerFn forwards the Event/view instance, NOT the button
        # node: node-mutating handlers must close over the node instead
        # (learned 12-08: runReport threw TypeError on btn.firstChild and the
        # button looked "dead" with zero visible reaction)
        srcjs = open(js_page).read()
        check("JS: no ui.createHandlerFn(this, …) node handlers",
              "ui.createHandlerFn(this" not in srcjs)
        check("JS: no firstChild.data label mutation (use textContent)",
              "firstChild.data" not in srcjs)
        # ui.toast does not exist in luci-base (only ui.addNotification);
        # calling it throws TypeError inside .then and surfaces as a bogus
        # "Report failed" (learned 12-08)
        check("JS: no ui.toast (not a luci-base API)", "ui.toast" not in srcjs)
        # LuCI's E(tag, second): a BARE NODE as second arg is treated as
        # ATTRS, not as a child - E('p', someElement) silently yields an
        # empty <p> (the settings save button was invisible for 14 revisions
        # this way; children must be passed as arrays).
        _jse = open(js_page).read()
        _jse_code = "\n".join(l for l in _jse.splitlines()
                               if not l.lstrip().startswith(("*", "//", "/*")))
        _known_str_or_array = {"rows", "badges", "label", "text", "hint", "title"}
        _badwrap = sorted({m.group(0) for m in __import__("re").finditer(
            r"E\('(\w+)', ([a-z][A-Za-z0-9_]*)\)", _jse_code)
            if m.group(2) not in _known_str_or_array})
        check("JS: E(tag, ident) second arg is only string/array var "
              "(Node second arg becomes empty wrapper)",
              not _badwrap, "-> " + ", ".join(_badwrap))
        # rpc.declare() only forwards keys listed in options.params - any
        # call argument object without a params schema silently sends {}
        # (set_pause then took the resume branch; learned 12-08). Every
        # server method that declares args must have a params schema here.
        import re as _re
        if os.path.isfile(ucode_mod):
            usrc2 = open(ucode_mod).read()
            needs = set(_re.findall(r"\t(\w+): \{\n(?:\t+//[^\n]*\n)*\t+args:", usrc2))
            blocks = _re.findall(r"const (call\w+) = rpc\.declare\(\{(.+?)\n\}\);", srcjs, _re.S)
            missing = []
            for name, body in blocks:
                mm = _re.search(r"method:\s*'(\w+)'", body)
                if mm and mm.group(1) in needs and 'params:' not in body:
                    missing.append(f"{name}->{mm.group(1)}")
            check("JS: rpc.declare params schema for every arg-taking method",
                  not missing, f"silently-dropped args: {missing}")
        # rpcd-ucode publishes string-hinted args as STRING policy and ubus
        # JSON bool/int values fail it (INVALID_ARGUMENT; set_pause, 12-08):
        # RPC arg literals must pass strings only
        import re as _re
        for lit in _re.findall(r"call[A-Z]\w*\(\s*\{[^{}]*\}", srcjs):
            badv = _re.findall(r":\s*(?:!(?!=)|true\b|false\b|\d)", lit)
            check(f"JS: RPC arg literals pass strings ({lit[:38]}...)",
                  not badv, f"non-string arg values {badv}")
        if os.path.isfile(ucode_mod):
            usrc = open(ucode_mod).read()
            for blk in _re.findall(r"args:\s*\{([^}]*)\}", usrc, _re.S):
                badd = _re.findall(r"'(Boolean|Bool|Int|Integer|Double|Array|Object)'", blk)
                check("ucode: no Boolean/Int arg hints (policy is STRING)",
                      not badd, f"{sorted(set(badd))}")
        for p in ("luci/awgwatchdog.js", "luci/amneziawg.js"):
            f = os.path.join(ROOT, p)
            if os.path.isfile(f):
                js_syntax(f)
    global STRICT_BUMP
    if "--require-bump" in args:
        STRICT_BUMP = True
    if "--live" in args or "--require-bump" in args:
        live_check(entries)
    if ROOT == pkgroot or not pkgroot:
        pass
    print(f"\n{CHECKS - len(FAILS)}/{CHECKS} checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())