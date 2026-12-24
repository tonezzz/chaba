#!/usr/bin/env python3
"""phone-driver — Playwright-style UI control for chaba-phone over adb.

Read AND drive the whole Android UI: snapshot the view tree (uiautomator
dump -> pruned JSON), tap/fill/swipe/key, launch apps, screenshot,
clipboard best-effort. No app changes needed — everything rides the
existing tailnet adb channel (idc03 keeps an authorized key; any host
with adb + tailnet reachability can connect to the phone endpoint).

This is the P-A control plane for the Chaba App test channel (card
honor-phone-devnest-edge-eval / OPS-0061 family): TESTING.md TCs are
meant to be expressed as driver invocations; results distill to MDDB
collection chaba-phone-test-runs (P-C wires the scheduled runner +
ansible actuator + Telegram RUN).

Selector syntax (resolved against the dumped UI tree, first match wins;
use --nth N for disambiguation):

    text=Save          exact text match
    text~=save         contains (case-insensitive)
    desc=Play          content-desc exact
    id=btn_ok          resource-id suffix match
    class=Button       short class name (android.widget.Button)
    pkg=com.foo        package name on the node's parent window
    xpath=//node[...]  minimal XPath: //node[@attr='v'] and //node[N]

Examples:
    phone-driver.py devices
    phone-driver.py foreground
    phone-driver.py snapshot | jq '.elements[] | select(.clickable)'
    phone-driver.py click "text=Voice" --nth 0
    phone-driver.py fill "class=EditText" "hello world"
    phone-driver.py swipe 500 1500 500 500 300
    phone-driver.py key back
    phone-driver.py launch dev.chaba.phone.debug/.MainActivity
    phone-driver.py wait "text=Chaba" --timeout 10
    phone-driver.py screenshot /tmp/screen.png
    phone-driver.py clipboard get

Env: PHONE_SERIAL (default: auto-pick sole 'device'), ADB (default adb),
PHONE_ADB_ENDPOINT (optional `adb connect` target tried first, e.g.
100.92.65.6:41165 — the phone-watchdog-published port).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ADB = os.environ.get("ADB", "adb")
SERIAL = os.environ.get("PHONE_SERIAL", "")
ENDPOINT = os.environ.get("PHONE_ADB_ENDPOINT", "")
DUMP_PATH = "/sdcard/_phone_driver_uidump.xml"

BOUNDS_RE = re.compile(r"^\[(\d+),(\d+)\]\[(\d+),(\d+)\]$")
KEYCODES = {
    "back": "KEYCODE_BACK", "home": "KEYCODE_HOME",
    "recents": "KEYCODE_APP_SWITCH", "enter": "KEYCODE_ENTER",
    "del": "KEYCODE_DEL", "wake": "KEYCODE_WAKEUP",
    "sleep": "KEYCODE_SLEEP", "power": "KEYCODE_POWER",
    "tab": "KEYCODE_TAB", "esc": "KEYCODE_ESCAPE",
    "dpad_up": "KEYCODE_DPAD_UP", "dpad_down": "KEYCODE_DPAD_DOWN",
    "dpad_left": "KEYCODE_DPAD_LEFT", "dpad_right": "KEYCODE_DPAD_RIGHT",
    "dpad_center": "KEYCODE_DPAD_CENTER",
    "vol_up": "KEYCODE_VOLUME_UP", "vol_down": "KEYCODE_VOLUME_DOWN",
    "mute": "KEYCODE_MUTE",
}
BOOL_ATTRS = ("clickable", "enabled", "scrollable", "checked",
              "focused", "selected", "long-clickable")
STR_ATTRS = ("text", "resource-id", "class", "package", "content-desc")


class DriverError(Exception):
    pass


def _adb(args: list[str], binary: bool = False, timeout: int = 30):
    """Run adb [-s serial] <args>; returns stdout (str or bytes)."""
    cmd = [ADB]
    if SERIAL:
        cmd += ["-s", SERIAL]
    cmd += args
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except FileNotFoundError:
        raise DriverError(f"adb not found ({ADB}) — install android-tools "
                          "or set ADB=")
    except subprocess.TimeoutExpired:
        raise DriverError(f"adb timeout: {' '.join(args)}")
    out = p.stdout if binary else p.stdout.decode("utf-8", "replace")
    if p.returncode != 0:
        err = (p.stderr or b"").decode("utf-8", "replace").strip()
        raise DriverError(f"adb {' '.join(args)} rc={p.returncode}: {err[:300]}")
    return out


def _devices() -> list[str]:
    out = _adb(["devices"])
    devs = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) == 2 and parts[1] == "device":
            devs.append(parts[0])
    return devs


def ensure_device() -> str:
    """Pick the target serial: env > endpoint connect > sole device."""
    global SERIAL
    if SERIAL:
        return SERIAL
    devs = _devices()
    if ENDPOINT and ENDPOINT not in devs:
        try:
            _adb(["connect", ENDPOINT], timeout=15)
        except DriverError:
            pass
        devs = _devices()
    if ENDPOINT and ENDPOINT in devs:
        SERIAL = ENDPOINT
        return SERIAL
    ready = [d for d in devs]
    if len(ready) == 1:
        SERIAL = ready[0]
        return SERIAL
    if not ready:
        raise DriverError("no adb device — set PHONE_SERIAL or "
                          "PHONE_ADB_ENDPOINT (watchdog publishes the "
                          "phone's TLS port, e.g. 100.92.65.6:41165)")
    raise DriverError(f"multiple devices {ready} — set PHONE_SERIAL")


def shell(cmd: str, timeout: int = 30) -> str:
    return _adb(["shell", cmd], timeout=timeout).strip()


def shell_bytes(cmd: str, timeout: int = 30) -> bytes:
    return _adb(["exec-out", cmd], binary=True, timeout=timeout)


# ---------- UI tree ----------

def dump_xml() -> str:
    """uiautomator dump -> XML string. Screen must be on & unlocked."""
    shell(f"uiautomator dump {DUMP_PATH} >/dev/null 2>&1", timeout=20)
    xml = shell(f"cat {DUMP_PATH}", timeout=20)
    if "<?xml" not in xml:
        raise DriverError("uiautomator dump produced no XML — screen off "
                          "or locked? try: key wake + swipe up")
    return xml[xml.index("<?xml"):]


def _bounds(el) -> tuple[int, int, int, int] | None:
    m = BOUNDS_RE.match(el.get("bounds", ""))
    if not m:
        return None
    x1, y1, x2, y2 = (int(g) for g in m.groups())
    return x1, y1, x2, y2


def parse_tree(xml_text: str) -> list[dict]:
    """Flatten the uiautomator XML into element dicts (document order)."""
    root = ET.fromstring(xml_text)
    elements = []
    for node in root.iter("node"):
        el = {"i": len(elements)}
        for a in STR_ATTRS:
            v = node.get(a)
            if v:
                el[a.replace("-", "_")] = v
        for a in BOOL_ATTRS:
            el[a.replace("-", "_")] = node.get(a) == "true"
        b = _bounds(node)
        if b:
            el["bounds"] = b
            el["center"] = [(b[0] + b[2]) // 2, (b[1] + b[3]) // 2]
        elements.append(el)
    return elements


def _short_class(cls: str) -> str:
    return cls.rsplit(".", 1)[-1] if cls else ""


def _match(el: dict, field: str, value: str, op: str) -> bool:
    if field == "class":
        actual = _short_class(el.get("class", ""))
    elif field == "id":
        actual = el.get("resource_id", "")
        # suffix match — app ids are long, selectors stay short
        if op == "=":
            return actual == value or actual.endswith("/" + value) \
                or actual.endswith(":" + value)
        return value.lower() in actual.lower()
    else:
        actual = el.get(field.replace("-", "_"), "") or ""
    if op == "=":
        return actual == value
    if op == "~=":
        return value.lower() in actual.lower()
    if op == "^=":
        return actual.lower().startswith(value.lower())
    return False


def resolve(elements: list[dict], selector: str,
            nth: int = 0) -> dict:
    """Resolve one selector to an element. Raises with candidates."""
    sel = selector.strip()
    if sel.startswith("xpath="):
        return _resolve_xpath(elements, sel[6:])
    if "=" not in sel:
        # bare word: try text exact, then desc, then id suffix
        for field in ("text", "content_desc", "id"):
            hits = [e for e in elements
                    if _match(e, field, sel, "=")]
            if hits:
                return _pick(hits, nth, sel)
        raise DriverError(f"selector {sel!r}: no text/desc/id match")
    field, _, rest = sel.partition("=")
    field = field.strip().lower()
    op = "="
    for o in ("~=", "^="):
        if field.endswith(o[:-1]) or rest.startswith(o):
            pass
    # operators attach to the value side: 'text~=foo' parses field='text~'
    m = re.match(r"^(text|desc|id|class|pkg|content-desc)(~?=|\^=)(.*)$",
                 sel)
    if not m:
        raise DriverError(f"bad selector {sel!r} — want field=value, "
                          "field~=substr, field^=prefix")
    field, oper, value = m.group(1), m.group(2), m.group(3)
    field = {"desc": "content-desc", "content-desc": "content_desc",
             "pkg": "package"}.get(field, field)
    hits = [e for e in elements if _match(e, field, value, oper)]
    if not hits:
        raise DriverError(f"selector {sel!r}: no match "
                          f"({len(elements)} elements scanned)")
    return _pick(hits, nth, sel)


def _pick(hits: list[dict], nth: int, sel: str) -> dict:
    # prefer visible-ish (has bounds) + enabled, document order
    ordered = sorted(hits, key=lambda e: (
        not e.get("enabled", True), not bool(e.get("bounds"))))
    if nth >= len(ordered):
        raise DriverError(f"selector {sel!r}: only {len(ordered)} "
                          f"match(es), --nth {nth} out of range")
    return ordered[nth]


def _resolve_xpath(elements: list[dict], path: str) -> dict:
    """Minimal xpath: //node[@attr='v'], //node[@attr='v'][N], //node[N]."""
    m = re.match(r"^//node(?:\[@([\w-]+)='([^']*)'\])?(?:\[(\d+)\])?$", path)
    if not m:
        raise DriverError("xpath supports only //node[@attr='v'][N]")
    attr, val, idx = m.group(1), m.group(2), m.group(3)
    hits = []
    for e in elements:
        if attr is None or e.get(attr.replace("-", "_")) == val:
            hits.append(e)
    if idx:
        n = int(idx)
        if n < 1 or n > len(hits):
            raise DriverError(f"xpath {path!r}: index {n} out of "
                              f"{len(hits)}")
        return hits[n - 1]
    if not hits:
        raise DriverError(f"xpath {path!r}: no match")
    return hits[0]


def snapshot(prune: bool = True) -> list[dict]:
    elements = parse_tree(dump_xml())
    if not prune:
        return elements
    # Keep nodes that carry information or are actionable; drop pure
    # layout containers (no text/desc/id and not clickable/scrollable).
    out = []
    for e in elements:
        informative = any(e.get(k) for k in
                          ("text", "content_desc", "resource_id"))
        actionable = any(e.get(k) for k in
                         ("clickable", "scrollable", "checked",
                          "focused", "long_clickable"))
        if informative or actionable or e.get("class", "").endswith(
                ("EditText", "Button", "ImageButton", "CheckBox",
                 "Switch", "RadioButton")):
            out.append(e)
    return out


# ---------- actions ----------

def tap(x: int, y: int):
    shell(f"input tap {x} {y}")


def cmd_snapshot(args):
    els = snapshot(prune=not args.raw)
    pkg = shell("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp' "
                "| head -2")
    print(json.dumps({"serial": SERIAL, "focus": pkg,
                      "count": len(els), "elements": els},
                     ensure_ascii=False))


def cmd_foreground(args):
    print(shell("dumpsys window | grep mCurrentFocus | head -1"))
    print(shell("dumpsys activity activities | grep -E "
                "'mResumedActivity|topResumedActivity' | head -2"))


def _center(el: dict) -> tuple[int, int]:
    c = el.get("center")
    if not c:
        raise DriverError(f"element {el.get('i')} has no bounds")
    return c[0], c[1]


def cmd_click(args):
    el = resolve(snapshot(), args.selector, args.nth)
    x, y = _center(el)
    tap(x, y)
    print(json.dumps({"clicked": {k: el.get(k) for k in
                                  ("i", "text", "content_desc",
                                   "resource_id", "class", "bounds")},
                      "at": [x, y]}))


def cmd_fill(args):
    el = resolve(snapshot(), args.selector, args.nth)
    x, y = _center(el)
    tap(x, y)
    time.sleep(0.4)
    if args.clear:
        # select-all + delete works on most fields
        shell("input keyevent --longpress KEYCODE_A 2>/dev/null || true")
        # META+A via `input keyevent` doesn't take meta; use broadcast-free
        # approach: move to end then send many DELs is unreliable — instead
        # rely on long-press select all via `input keyevent 29 --longpress`
        # isn't standard either. Best-effort: KEYCODE_MOVE_END + DEL xN.
        shell("input keyevent KEYCODE_MOVE_END")
        for _ in range(min(len(args.text) + 40, 200)):
            shell("input keyevent KEYCODE_DEL")
        time.sleep(0.2)
    text = args.text.replace(" ", "%s")
    shell(f"input text {text}")
    print(json.dumps({"filled": {k: el.get(k) for k in
                                 ("i", "text", "resource_id", "class")},
                      "value": args.text}))


def cmd_swipe(args):
    if args.selector:
        el = resolve(snapshot(), args.selector, args.nth)
        x1, y1 = _center(el)
        x2 = args.x2 if args.x2 is not None else x1
        y2 = args.y2 if args.y2 is not None else y1 - 800
        dur = args.duration or 300
        shell(f"input swipe {x1} {y1} {x2} {y2} {dur}")
    else:
        if None in (args.x1, args.y1, args.x2, args.y2):
            raise DriverError("swipe needs x1 y1 x2 y2 or a selector")
        dur = args.duration or 300
        shell(f"input swipe {args.x1} {args.y1} {args.x2} {args.y2} {dur}")
    print(json.dumps({"swiped": True}))


def cmd_key(args):
    kc = KEYCODES.get(args.name.lower(), args.name.upper())
    shell(f"input keyevent {kc}")
    print(json.dumps({"key": kc}))


def cmd_launch(args):
    if "/" in args.target or args.target.startswith("."):
        comp = args.target if "/" in args.target else \
            f"{args.pkg}/{args.target}"
        shell(f"am start -n {comp}")
    else:
        shell(f"monkey -p {args.target} -c android.intent.category.LAUNCHER "
              "1 >/dev/null")
    print(json.dumps({"launched": args.target}))


def cmd_wait(args):
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        try:
            els = snapshot()
        except DriverError:
            time.sleep(0.5)
            continue
        try:
            el = resolve(els, args.selector, args.nth)
            print(json.dumps({"found": True, "element": el,
                              "waited_s": round(
                                  args.timeout - (deadline - time.time()),
                                  2)}))
            return
        except DriverError:
            time.sleep(0.7)
    raise DriverError(f"timeout {args.timeout}s waiting for {args.selector!r}")


def cmd_exists(args):
    try:
        el = resolve(snapshot(), args.selector, args.nth)
    except DriverError:
        print(json.dumps({"exists": False}))
        sys.exit(1)
    print(json.dumps({"exists": True, "element": el}))


def cmd_screenshot(args):
    data = shell_bytes("screencap -p", timeout=20)
    if not data.startswith(b"\x89PNG"):
        raise DriverError("screencap did not return PNG — screen off?")
    out = args.out or f"/tmp/phone-screen-{int(time.time())}.png"
    with open(out, "wb") as f:
        f.write(data)
    print(json.dumps({"screenshot": out, "bytes": len(data)}))


def cmd_clipboard(args):
    op = args.op
    if op == "set":
        # `cmd clipboard` isn't universal; service call is fragile.
        # input-keyevent paste works when a field is focused:
        shell(f"cmd clipboard set-text 2>/dev/null || true")
        raise DriverError("clipboard set: Android restricts background "
                          "clipboard writes — focus a text field and use "
                          "fill, or set via the app under test")
    # get: try cmd clipboard (Android 12+ has `cmd clipboard`)
    out = shell("cmd clipboard get 2>&1 || service call clipboard "
                "1 2>&1 || true", timeout=10)
    print(json.dumps({"clipboard_raw": out[:500]}))


def cmd_shell(args):
    """Escape hatch: run an adb shell command, return stdout."""
    print(shell(args.command, timeout=args.timeout))


def cmd_devices(args):
    for d in _devices():
        print(d)


def main() -> int:
    global SERIAL
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--serial", default=SERIAL, help="adb serial")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("devices", help="list adb devices")
    p.set_defaults(fn=cmd_devices)

    p = sub.add_parser("snapshot", help="dump + prune UI tree as JSON")
    p.add_argument("--raw", action="store_true", help="unpruned XML nodes")
    p.set_defaults(fn=cmd_snapshot)

    p = sub.add_parser("foreground", help="current focused window/activity")
    p.set_defaults(fn=cmd_foreground)

    p = sub.add_parser("click", help="tap element center")
    p.add_argument("selector")
    p.add_argument("--nth", type=int, default=0)
    p.set_defaults(fn=cmd_click)

    p = sub.add_parser("fill", help="tap field and type text")
    p.add_argument("selector")
    p.add_argument("text")
    p.add_argument("--nth", type=int, default=0)
    p.add_argument("--clear", action="store_true")
    p.set_defaults(fn=cmd_fill)

    p = sub.add_parser("swipe", help="swipe coords or from element")
    p.add_argument("x1", type=int, nargs="?")
    p.add_argument("y1", type=int, nargs="?")
    p.add_argument("x2", type=int, nargs="?")
    p.add_argument("y2", type=int, nargs="?")
    p.add_argument("--selector", default=None)
    p.add_argument("--nth", type=int, default=0)
    p.add_argument("--duration", type=int, default=None)
    p.set_defaults(fn=cmd_swipe)

    p = sub.add_parser("key", help="keyevent by name or KEYCODE_*")
    p.add_argument("name")
    p.set_defaults(fn=cmd_key)

    p = sub.add_parser("launch", help="launch package or pkg/.Activity")
    p.add_argument("target")
    p.add_argument("--pkg", default="")
    p.set_defaults(fn=cmd_launch)

    p = sub.add_parser("wait", help="poll snapshot until selector appears")
    p.add_argument("selector")
    p.add_argument("--nth", type=int, default=0)
    p.add_argument("--timeout", type=float, default=10)
    p.set_defaults(fn=cmd_wait)

    p = sub.add_parser("exists", help="selector present? (rc 0/1)")
    p.add_argument("selector")
    p.add_argument("--nth", type=int, default=0)
    p.set_defaults(fn=cmd_exists)

    p = sub.add_parser("screenshot", help="PNG screenshot to file")
    p.add_argument("out", nargs="?", default=None)
    p.set_defaults(fn=cmd_screenshot)

    p = sub.add_parser("clipboard", help="clipboard get (set is restricted)")
    p.add_argument("op", choices=["get", "set"])
    p.add_argument("text", nargs="?", default="")
    p.set_defaults(fn=cmd_clipboard)

    p = sub.add_parser("shell", help="raw adb shell escape hatch")
    p.add_argument("command")
    p.add_argument("--timeout", type=int, default=30)
    p.set_defaults(fn=cmd_shell)

    args = ap.parse_args()
    if args.serial:
        SERIAL = args.serial
    try:
        ensure_device()
        args.fn(args)
    except DriverError as e:
        print(f"phone-driver: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
