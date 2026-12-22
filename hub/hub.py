"""Bifrost hub: turns outlet names into RF codes and back, serves the dashboard, and the
status of the whole thing for the d-mediaserver home page.

  bifrost/outlet/<id>/set    ON / OFF  -> publishes the outlet's code on 433/send
  433/receive  <code>                  -> bifrost/outlet/<id>/state ON / OFF (retained)
  :8582/                               -> the dashboard (dashboard/)
  :8582/api/status.json                -> broker, Homebridge, RF bridge, outlets (CORS open)
  POST :8582/api/outlets/<id>          -> {"on": true} switches the outlet, as /set does
  POST :8582/api/outlets                -> {"name": "Lamp", "on": "<code>", "off": "<code>"}: a new outlet,
                                          kept in EDITS_FILE with the new names of outlets.toml's
  PATCH :8582/api/outlets/<id>         -> {"name": "Lamp"}: renames it; DELETE removes one added so
  POST :8582/api/homebridge            -> {}: Homebridge gets the outlets as they are, and restarts if they changed
  PUT  :8582/api/outlets/<id>/schedule -> [{"at": "08:30", "on": true, "days": [1-7]}, ...]: the outlet's
                                          schedule, kept in SCHEDULES_FILE and applied by the hub
  POST :8582/api/presences/<id>        -> {"idle": 12.5}: s since the last key or mouse move at the desk,
                                          from desk/desk.py on the Mac, every minute and as soon as it is used

  bifrost/cover/<id>/set     0-100 / OPEN / CLOSE / STOP -> moves the cover (0 = up, 100 = open)
  bifrost/cover/<id>/press   up / down / stop -> the button as on the remote; stop comes by itself
                             once the measured time is over, the motor never stopping on its own
  bifrost/cover/<id>/declare 0-100 -> where the cover really is, nothing moves: the estimate was wrong
  bifrost/cover/<id>/position, /target, /state           <- retained, for HomeKit and the next start
  POST :8582/api/covers/<id>           -> {"position": 100}, {"stop": true}, {"press": "up"} or
                                          {"declare": 0}, as /set, /press and /declare do

  bifrost/projector/<id>/set  ON / OFF, /key  DPAD_UP..., /app/set  <package> or home -> over ADB
  bifrost/projector/<id>/state  ON / OFF, /app  <package>, home or screensaver  <- retained, from its
                                                 launcher's heartbeat, or a look over adb without one
  POST :8582/api/projectors/<id>       -> {"on": true}, {"key": "HOME"}, {"app": "<package>"},
                                          {"tap": [x, y]} (0-1 across the screen, from the top left),
                                          {"focus": true} (the lens focuses again), {"restart": true} or
                                          {"close": ["<package>", ...]} (those apps stopped, all at once:
                                          never the vital one nor those the projector keeps)
  GET :8582/api/projectors/<id>/screen.mjpg  -> what the projector shows, as Vysor would (MJPEG)
  POST :8582/api/projectors/<id>/heartbeat   -> {"on": true, "app": "home"}: its launcher (Pensieve) says
                                                how it is, every 10 s and as soon as something changes
  GET :8582/api/projectors/<id>/orders       -> the orders for the launcher, as Server-Sent Events: a key of
                                                LAUNCHER_KEYS, an app to open or a tap, which it does itself

The codes live in outlets.toml, and in EDITS_FILE for the outlets added from the dashboard.
Homebridge gets those through its UI's API (HB_UI_USER, HB_UI_PASS): the dashboard asks once
its changes are made, and the hub at its start, a deploy having put back the outlets of
outlets.toml alone. 433/receive carries both the remote's presses and
every code the bridge sends, so the state follows whoever switched the outlet.

A schedule is a few rules per outlet, set from the dashboard: on or off at a time of day, on the
days of the week given (1 = Monday). Every 10 s the hub looks for the rule in force, the latest
one that fell within the last 24 h, and applies it once: at its time, or as soon as the hub is
back when it missed it. Switched by hand afterwards, the outlet stays so until the next rule.

A presence (the desk) switches its outlet with whoever sits there: the Mac tells how long its
keyboard and mouse have been idle; fresh use with nobody seen there turns the outlet on, and
`away` (15 min) without any turns it off. Only those two moments switch: turned off by hand at
the desk, the outlet stays off until the next comeback. The Mac asleep or gone says nothing, and
the outlet goes off all the same.

A cover (the projection screen) does not say where it is either: the hub sends up or down,
then stop when the time measured for that distance is over, and follows the remote's
presses the same way. The motor never stops on its own, not even at the top: every move
the hub starts ends with a stop, at the latest when the measured time is over. When the
estimate is wrong (a code the screen never got), /press moves it by hand as the remote
would, and /declare tells the hub where the screen really is.

The projector (Google TV) ignores power keys from the Google TV remote protocol, so the hub
drives it with adb (network debugging on, this hub allowed once on the projector's screen).
Asleep for long, its Wi-Fi lets adb through only now and then: an ON or OFF tries again for
3 minutes, dropping the dead connection adb keeps between two tries.
Its address follows it, no fixed lease: out of reach, the hub asks every address of its network
which one is the projector, by its Cast id (see search).
Its launcher, always alive in it, sends a heartbeat every 10 s and at once when the projector wakes,
dreams, falls asleep or shows another app: on and the app in front come from it, with no adb and no
wait for the next look. Fresh beats (HEARTBEAT_FOR), and the watch leaves adb alone; silent, as it is
once asleep or without its launcher, the watch looks over adb as before. A beat from another address
than adb's moves adb there, once the Cast server there has said it is the projector: behind Docker,
the address a beat comes from may be the host's.
The launcher also keeps a stream of orders open (see orders): linked, awake and beating, it gets the
keys it knows (the arrows, select, back, home, the volume, play/pause, settings), the apps to open and
the taps, and does them itself, with no adb: adb off, the remote still works. Anything else (on, off,
the other keys, focus, close, restart, the mirror) goes over adb as before, and so does everything
while the launcher is not linked.
When it turns on, from anywhere, its screen comes down; when it has been off for 5 minutes,
the screen goes up (turned back on before that, the screen stays).
It focuses as it wakes, before the screen is down: once the screen had the time to come down,
the hub has it focus again (focus = the broadcast action that does it).

Its health is checked every minute while it is on (memory, the vital process that drives the
light): see checkup. A restart (nightly at reboot_at, or once the vital process was killed)
happens only while nobody watches, on the launcher or the screensaver. Asleep, the hub leaves
it alone but for a look every minute: woken up every 5 s all night, it is the suspect when it
hangs as it turns on, no light and no network, until unplugged.

The screen comes from the scrcpy server, pushed to the projector and started only while someone
watches: it sends H.264, ffmpeg turns it into JPEGs that any browser shows, iPhone included, with
no HTTPS. Netflix and the other DRM apps show black, as with any mirroring.

Standard library only, plus the adb, ffmpeg and scrcpy-server binaries: a minimal MQTT 3.1.1 client (connect,
subscribe, QoS 0 publishes, ping) is all the hub needs."""
from __future__ import annotations

import collections
import concurrent.futures
import ipaddress
import itertools
import json
import logging
import os
import queue
import random
import re
import socket
import struct
import subprocess
import threading
import time
import tomllib
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, time as daytime, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BROKER = os.environ.get("MQTT_HOST", "mosquitto")
USER, PASS = os.environ.get("MQTT_USER", ""), os.environ.get("MQTT_PASS", "")
HOMEBRIDGE = (os.environ.get("HOMEBRIDGE_HOST", "host.docker.internal"), 8581)
# the Homebridge UI's login: the hub puts the dashboard's outlets into its config through it
HB_LOGIN = {"username": os.environ.get("HB_UI_USER", ""), "password": os.environ.get("HB_UI_PASS", "")}
HB_TIMEOUT = 20  # s per call to the Homebridge UI
HB_RETRY = 60    # s between two tries to give Homebridge the outlets after a start
PORT = int(os.environ.get("STATUS_PORT", "8582"))
DASHBOARD_DIR = Path(os.environ.get("DASHBOARD_DIR", Path(__file__).resolve().parent.parent / "dashboard"))
BRIDGE_TIMEOUT = 60  # the bridge says "online" every 10 s
CONFIG = tomllib.loads(Path(os.environ.get("OUTLETS_FILE", "/app/outlets.toml")).read_text())
TOML_OUTLETS, COVERS = CONFIG.get("outlet", []), CONFIG.get("cover", [])
EDITS_FILE = Path(os.environ.get("OUTLET_EDITS_FILE", "/data/outlets.json"))  # the outlets added or renamed from the dashboard
CODE_RE = re.compile(r"\d{1,10}")  # a decimal RF code, as 433/receive carries it
MAX_NAME = 40


def _load_edits() -> dict:
    """The edits file: {"added": [{id, name, on, off}], "names": {id: name}}, the new names of
    outlets.toml's. An added outlet whose id came into outlets.toml since is outlets.toml's.
    Missing or unreadable, there is no edit."""
    try:
        data = json.loads(EDITS_FILE.read_text())
    except (OSError, ValueError):
        data = {}
    toml = {o["id"] for o in TOML_OUTLETS}
    return {"added": [o for o in data.get("added", []) if o["id"] not in toml],
            "names": {oid: n for oid, n in data.get("names", {}).items() if oid in toml}}


def _index(edits: dict) -> None:
    """The outlets, outlets.toml's then the dashboard's, under their latest names, and their lookups."""
    global OUTLETS, BY_ID, BY_CODE
    OUTLETS = [{**o, "name": edits["names"].get(o["id"], o["name"])} for o in TOML_OUTLETS] + edits["added"]
    BY_ID = {o["id"]: o for o in OUTLETS}
    BY_CODE = {str(o[k]): (o["id"], k == "on") for o in OUTLETS for k in ("on", "off")}


edits = _load_edits()
_index(edits)
SCHEDULES_FILE = Path(os.environ.get("SCHEDULES_FILE", "/data/schedules.json"))  # the outlets' schedules, set from the dashboard
TIME_RE = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
MAX_RULES = 20       # per outlet
SCHEDULE_TICK = 10   # s between two looks at the clock
ALL_DAYS = list(range(1, 8))
PRESENCES = CONFIG.get("presence", [])
PRESENCE_BY_ID = {d["id"]: d for d in PRESENCES}
FRESH = 60  # s: idle for less, someone is there right now (the Mac tells every minute)
for _d in PRESENCES:
    if _d.get("outlet") not in BY_ID:
        raise SystemExit(f"presence {_d['id']}: outlet = {_d.get('outlet')!r} is no outlet of outlets.toml")
COVER_BY_ID = {c["id"]: c for c in COVERS}
COVER_CODES = {str(c[k]): (c["id"], k) for c in COVERS for k in ("up", "down", "stop")}
PROJECTORS = CONFIG.get("projector", [])
PROJECTOR_BY_ID = {p["id"]: p for p in PROJECTORS}
# where each projector was found last, and its Cast id: {id: {"adb": "ip:port", "udn": "..."}}
WHEREABOUTS_FILE = Path(os.environ.get("WHEREABOUTS_FILE", "/data/projectors.json"))
CAST_PORT = 8008     # the projector's Cast server tells its name and id, adb or not
CAST_TIMEOUT = 1     # s per address while searching the network
SEARCH_EVERY = 300   # s between two searches of the network while the projector is out of reach
SEARCHERS = 64       # addresses asked at once
ADB = os.environ.get("ADB", "adb")
PROJECTOR_POLL = 5  # s between two looks at the projector
LINK_KEEPALIVE = 10  # s between two comments on the orders stream while there is no order: the launcher drops a stream quiet for 45 s
# the keys the launcher does itself (accessibility actions, the volume, play/pause, its own panel); the others go over adb
LAUNCHER_KEYS = frozenset({"DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT", "DPAD_CENTER", "HOME", "BACK",
                           "VOLUME_UP", "VOLUME_DOWN", "VOLUME_MUTE", "MEDIA_PLAY_PAUSE", "SETTINGS"})
HEARTBEAT_FOR = 30  # s a heartbeat stands for: the launcher sends one every 10 s, the watch needs no adb meanwhile
ASLEEP_POLL = 60    # s between two looks once it sleeps: each one wakes its Wi-Fi, and woken every 5 s
                    # all night long, it is the suspect when it hangs as it turns on, no light until unplugged
WAKE_FOR = 180      # s an ON or OFF keeps trying: in deep sleep the projector's Wi-Fi answers adb only now and then
WAKE_RETRY = 2      # s between two tries
CLOSE_AFTER = 300   # s off before the screen goes up: a change of mind does not roll it up and down
CHECKUP_EVERY = 60  # s between two checkups of the projector's health
MEMORY_FLOOR = 200  # MB available under which the apps left in the background are killed
RESTART_GAP = 3600  # s: no second restart for health within that long, whatever happens
RESTART_FOR = 300   # s a restart may take before the projector answers again
RESTART_SETTLE = 20  # s after adb reboot before asking whether it is back: before, the old one may still answer
NIGHT_WINDOW = 3 * 3600  # s after reboot_at the nightly restart may still happen, once nobody watches
MIN_UPTIME = 3 * 3600    # s: a projector up for less needs no nightly restart
# adb shell goes through a shell on the projector: only these ever reach it from a payload
KEY_RE = re.compile(r"[A-Z][A-Z0-9_]{0,39}")
PACKAGE_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")
MAX_CLOSE = 200     # apps one close may stop: one adb command
SCRCPY_SERVER = os.environ.get("SCRCPY_SERVER", "/opt/scrcpy-server.jar")  # from the Dockerfile
SCRCPY_VERSION = os.environ.get("SCRCPY_VERSION", "5.0.1")  # the server refuses any other client version
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
MIRROR_PORT = 27183   # the first projector's local end of the adb forward, the next one +1...
MIRROR_SIZE = 1280    # px, the longest side
MIRROR_FPS = 15
MIRROR_LINGER = 10    # s the mirror keeps running once nobody watches: a reload does not restart it
# H.264 in, JPEGs out. yuvj420p: the JPEG encoder takes only full-range colours, and the projector
# sends limited range. No -fflags nobuffer nor -flags low_delay: with either, no picture comes out.
TO_MJPEG = ["-loglevel", "error", "-probesize", "32", "-analyzeduration", "0", "-f", "h264", "-i", "pipe:0",
            "-pix_fmt", "yuvj420p", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "6", "pipe:1"]
MIRROR_START = 15     # s for the first picture, else the viewer gets an error
MIRROR_REPEAT = 1     # s: a still screen sends no picture, the viewer gets the last one again
REVERSE_PAUSE = 0.5   # s between stop and the other direction
ECHO_WINDOW = 3       # s: the bridge repeats what it sends on 433/receive
log = logging.getLogger("hub")

state = {"broker": False, "bridge_seen": None, "last_code": None, "outlets": {},
         # pos: % at `since` (None = unknown), dir: +1 opening (down), -1 closing (up), 0 stopped
         "covers": {c["id"]: {"pos": None, "dir": 0, "since": 0.0, "target": None, "run": None, "sent": {}}
                    for c in COVERS},
         # on: True / False / None (unreachable), known: the last on that was not None
         # closes_at: when the screen goes up, the projector being off since close_after
         # memory: MB available at the last checkup, vital_deaths: times the vital process was killed,
         # due: why it restarts as soon as nobody watches, restarting: adb reboot sent, not back yet
         "projectors": {p["id"]: {"on": None, "known": None, "app": None, "error": None, "at": None, "closes_at": None,
                                  "memory": None, "vital_deaths": 0, "due": None, "restarting": False,
                                  "restarted_at": None, "restart_reason": None}
                        for p in PROJECTORS},
         # present: the outlet was turned on for someone there, last: monotonic time of their last key or move
         "presences": {d["id"]: {"present": False, "last": None} for d in PRESENCES}}
vitals: dict[str, str | None] = {p["id"]: None for p in PROJECTORS}  # its pid at the last checkup
nights: dict[str, object] = {p["id"]: None for p in PROJECTORS}       # the date of the last nightly restart
last_restart: dict[str, float] = {p["id"]: float("-inf") for p in PROJECTORS}  # monotonic time of the last one
for _p in PROJECTORS:  # these end up in shell commands
    for _k in ("vital", "focus"):
        if _k in _p and not PACKAGE_RE.fullmatch(_p[_k]):
            raise SystemExit(f"projector {_p['id']}: {_k} = {_p[_k]!r} is no package or action name")
    if not isinstance(_p.get("keep", []), list) or not all(isinstance(k, str) and k for k in _p.get("keep", [])):
        raise SystemExit(f"projector {_p['id']}: keep = {_p['keep']!r}, expected a list of package name beginnings")
    if "reboot_at" in _p and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", _p["reboot_at"]):
        raise SystemExit(f"projector {_p['id']}: reboot_at = {_p['reboot_at']!r}, expected HH:MM")
pokes = {p["id"]: threading.Event() for p in PROJECTORS}      # look at the projector now
heartbeats: dict[str, float] = {}                              # monotonic time of the last heartbeat, per projector
links: dict[str, queue.Queue] = {}                             # the launcher's open stream of orders, per projector
senders: dict[str, tuple[float, str]] = {}                     # the last address a heartbeat came from that was not adb's: when, which
orders = {p["id"]: 0 for p in PROJECTORS}                      # the last order's number: a newer one ends the tries of an older
adb_locks = {p["id"]: threading.Lock() for p in PROJECTORS}   # one adb command at a time
lock = threading.Lock()
conn: socket.socket | None = None  # the broker connection, shared with the web server
send_lock = threading.Lock()       # one packet at a time on it, from either thread
last_out = 0.0                     # monotonic time of the last packet sent to the broker
KEEPALIVE = 60                     # s, told to the broker: it drops a client silent for 1.5 x that


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _str(s: str) -> bytes:
    b = s.encode()
    return struct.pack("!H", len(b)) + b


def _packet(kind: int, body: bytes) -> bytes:
    n, length = len(body), b""
    while True:
        n, digit = divmod(n, 128)
        length += bytes([digit | (0x80 if n else 0)])
        if not n:
            return bytes([kind]) + length + body


def _read(sock: socket.socket) -> tuple[int, bytes]:
    def exact(n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("broker closed the connection")
            buf += chunk
        return buf
    kind = exact(1)[0]
    n, shift = 0, 0
    while True:
        digit = exact(1)[0]
        n |= (digit & 0x7F) << shift
        shift += 7
        if not digit & 0x80:
            return kind, exact(n)


def _send(sock: socket.socket, data: bytes) -> None:
    global last_out
    with send_lock:
        sock.sendall(data)
        last_out = time.monotonic()


def publish(sock: socket.socket, topic: str, payload: str, retain: bool = False) -> None:
    _send(sock, _packet(0x31 if retain else 0x30, _str(topic) + payload.encode()))


def rf(device: dict, key: str) -> str:
    """The 433/send payload: the code, and the pulse length in us when the remote is not at 350."""
    return f"{device[key]} {device['pulse']}" if device.get("pulse") else str(device[key])


def switch(sock: socket.socket, outlet: dict, on: bool) -> None:
    publish(sock, "433/send", rf(outlet, "on" if on else "off"))
    log.info("%s -> %s", outlet["id"], "ON" if on else "OFF")


def _position(cid: str) -> float | None:
    """Where the cover is now, from where it was and how long it has moved. Under lock."""
    c, cfg = state["covers"][cid], COVER_BY_ID[cid]
    if c["pos"] is None or not c["dir"]:
        return c["pos"]
    full = cfg["open_time"] if c["dir"] > 0 else cfg["close_time"]
    return min(100.0, max(0.0, c["pos"] + c["dir"] * 100 * (time.time() - c["since"]) / full))


def _cover_set(cid: str, direction: int, pos: float | None = ..., target: int | None = ...) -> None:
    """Changes the direction (keeping the position reached so far) and publishes it all, retained."""
    with lock:
        c = state["covers"][cid]
        c["pos"] = _position(cid) if pos is ... else pos
        c["dir"], c["since"] = direction, time.time()
        if target is not ...:
            c["target"] = target
        elif not direction and c["pos"] is not None:
            c["target"] = round(c["pos"])  # stopped: HomeKit shows a move until target = position
        pos, target = c["pos"], c["target"]
    sock = conn
    if sock is None:
        return
    base = f"bifrost/cover/{cid}"
    if pos is not None:
        publish(sock, f"{base}/position", str(round(pos)), retain=True)
    if target is not None:
        publish(sock, f"{base}/target", str(target), retain=True)
    publish(sock, f"{base}/state", {1: "INCREASING", -1: "DECREASING", 0: "STOPPED"}[direction], retain=True)


def _press(cid: str, key: str) -> None:
    sock = conn
    if sock is None:
        raise ConnectionError("the broker is not connected")
    with lock:
        state["covers"][cid]["sent"][str(COVER_BY_ID[cid][key])] = time.time()
    publish(sock, "433/send", rf(COVER_BY_ID[cid], key))
    log.info("%s -> %s", cid, key)


def _run(cid: str, target: int | None, press: bool, run: threading.Event) -> None:
    """Moves to target (None: stop). press=False only follows a move the remote started."""
    try:
        if target is None:
            _press(cid, "stop")
            return _cover_set(cid, 0)
        _move_to(cid, target, press, run)
    except OSError as e:  # the broker went away mid-move: where the cover stopped is unknown
        _lost(cid, e)
    finally:
        _done(cid, run)


def _move_to(cid: str, target: int, press: bool, run: threading.Event) -> None:
    with lock:
        pos, moving = _position(cid), state["covers"][cid]["dir"]
    if pos is None:  # unknown: all the way up first, then it is 0. Not pressing (following
        if not press and target:  # the remote): only its up gets there, a down stays unknown
            return
        if _to_the_top(cid, target, press, run):
            return
        pos, moving = 0.0, 0
    d = 1 if target > pos else -1 if target < pos else 0
    if press and moving and moving != d and _stop_first(cid, run):
        return
    if d == 0:
        return _cover_set(cid, 0, target=target)
    _travel(cid, pos, target, press, run)


def _to_the_top(cid: str, target: int, press: bool, run: threading.Event) -> bool:
    """Up for a whole close_time, from wherever it is: then it is at 0. True when cancelled on the way."""
    if press:
        _press(cid, "up")
    _cover_set(cid, -1, target=target)
    if run.wait(COVER_BY_ID[cid]["close_time"]):
        return True
    if press:
        _press(cid, "stop")
    _cover_set(cid, 0, pos=0.0)
    return False


def _stop_first(cid: str, run: threading.Event) -> bool:
    """Stop, and the pause before the other direction. True when cancelled meanwhile."""
    _press(cid, "stop")
    _cover_set(cid, 0)
    return run.wait(REVERSE_PAUSE)


def _travel(cid: str, pos: float, target: int, press: bool, run: threading.Event) -> None:
    """From pos to target (not there yet), for the share of the measured time that distance takes."""
    cfg, d = COVER_BY_ID[cid], 1 if target > pos else -1
    if press:
        _press(cid, "down" if d > 0 else "up")
    _cover_set(cid, d, target=target)
    duration = abs(target - pos) / 100 * (cfg["open_time"] if d > 0 else cfg["close_time"])
    if run.wait(duration):
        return
    if press:
        _press(cid, "stop")
    _cover_set(cid, 0, pos=float(target))


def _lost(cid: str, e: OSError) -> None:
    log.warning("%s: %s", cid, e)
    with lock:
        state["covers"][cid].update(pos=None, dir=0)


def _done(cid: str, run: threading.Event) -> None:
    with lock:
        if state["covers"][cid]["run"] is run:
            state["covers"][cid]["run"] = None


def _manual(cid: str, key: str, run: threading.Event) -> None:
    """Up or down pressed by hand from the hub: as on the remote, no reckoning of the distance,
    but stop comes by itself once the measured time is over, the motor never stopping on its own."""
    cfg = COVER_BY_ID[cid]
    d = 1 if key == "down" else -1
    try:
        with lock:
            moving = state["covers"][cid]["dir"]
        if moving and moving != d and _stop_first(cid, run):
            return
        _press(cid, key)
        _cover_set(cid, d, target=100 if d > 0 else 0)
        if run.wait(cfg["open_time"] if d > 0 else cfg["close_time"]):
            return
        _press(cid, "stop")
        if d < 0:  # a whole close_time up: at the top, wherever it started
            _cover_set(cid, 0, pos=0.0)
        else:      # down from unknown stays unknown; from a known place, the estimate followed
            _cover_set(cid, 0)
    except OSError as e:
        _lost(cid, e)
    finally:
        _done(cid, run)


def _start(cid: str, fn, *args) -> None:
    """Runs fn(cid, *args, run) in the background, cancelling the move under way."""
    with lock:
        c = state["covers"][cid]
        if c["run"]:
            c["run"].set()
        run = c["run"] = threading.Event()
    threading.Thread(target=fn, args=(cid, *args, run), daemon=True, name=f"cover-{cid}").start()


def move(cid: str, target: int | None, press: bool = True) -> None:
    """Starts a move to target (None: stop), cancelling the one under way."""
    _start(cid, _run, target, press)


def heard(cid: str, key: str) -> None:
    """A code of the cover on 433/receive that the hub did not send: someone used the remote."""
    log.info("%s <- %s (remote)", cid, key)
    follow(cid, key)


def press(cid: str, key: str) -> None:
    """The button by hand: stop, or up / down with a stop of the hub's own at the measured time."""
    if key == "stop":
        return move(cid, None)
    _start(cid, _manual, key)


def declare(cid: str, pos: int) -> None:
    """Where the cover really is, from someone who sees it: the estimate starts again from there.
    Nothing moves; a move under way is stopped first."""
    log.info("%s = %s %% (declared)", cid, pos)
    with lock:
        c = state["covers"][cid]
        if c["run"]:
            c["run"].set()
            c["run"] = None
        moving, c["lost"] = c["dir"], False
    if moving:
        _press(cid, "stop")
    _cover_set(cid, 0, pos=float(pos), target=pos)


def follow(cid: str, key: str) -> None:
    """Keeps the estimate going behind the remote's button; its stop is for whoever holds it."""
    with lock:
        c = state["covers"][cid]
        if c["run"]:
            c["run"].set()
            c["run"] = None
    if key == "stop":
        return _cover_set(cid, 0)
    # the remote's up and down run to the end: follow until then (down stops below 100 %,
    # at the bottom of the screen, but 100 % is as far as the estimate goes)
    move(cid, 100 if key == "down" else 0, press=False)


def _press_order(topic: str, payload: str, cid: str, value: str) -> None:
    if value not in ("UP", "DOWN", "STOP"):
        return log.warning("ignored %s = %r (not up, down or stop)", topic, payload)
    press(cid, value.lower())


def _declare_order(topic: str, payload: str, cid: str, value: str) -> None:
    if not (value.isdigit() and int(value) <= 100):
        return log.warning("ignored %s = %r (not 0-100)", topic, payload)
    declare(cid, int(value))


def _set_order(topic: str, payload: str, cid: str, value: str) -> None:
    target = {"OPEN": 100, "CLOSE": 0, "STOP": None}.get(value, value)
    if target is not None and not (isinstance(target, int) or target.isdigit() and int(target) <= 100):
        return log.warning("ignored %s = %r (not 0-100, OPEN, CLOSE or STOP)", topic, payload)
    move(cid, None if target is None else int(target))


COVER_ORDERS = {"press": _press_order, "declare": _declare_order, "set": _set_order}


def _restore(cid: str, cmd: str, value: str) -> None:
    """The broker's memory, at (re)connection: where the cover was left."""
    with lock:
        c = state["covers"][cid]
        if c["dir"] or c["run"]:
            return
        if cmd == "state" and value != "STOPPED":
            c.update(pos=None, lost=True)  # the hub stopped mid-move: the motor went on
        elif cmd == "position" and value.isdigit() and c["pos"] is None and not c.get("lost"):
            c["pos"] = min(100.0, float(value))


def on_cover(topic: str, payload: str, retained: bool) -> None:
    _, _, cid, cmd = topic.split("/")
    if cid not in COVER_BY_ID:
        return log.warning("ignored %s (unknown cover)", topic)
    value = payload.strip().upper()
    if cmd in COVER_ORDERS:
        return COVER_ORDERS[cmd](topic, payload, cid, value)
    if retained:  # else our own publishes coming back
        _restore(cid, cmd, value)


def adb(projector: dict, *args: str) -> str:
    """Runs adb against the projector. Raises OSError when it fails or the projector is away."""
    try:
        r = subprocess.run([ADB, "-s", projector["adb"], *args], capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired as e:
        raise OSError("adb: no answer in 10 s") from e
    if r.returncode:
        raise OSError((r.stderr.strip() or r.stdout.strip() or f"adb exit {r.returncode}").splitlines()[-1])
    return r.stdout


SCREENSAVER = "screensaver"  # the app in front while the projector dreams
HOME = "home"  # the app in front when it is the launcher, whichever it is; as an app to open, the HOME key


def probe(projector: dict) -> tuple[bool, str | None]:
    """Awake or asleep, and the app in front. Dreaming (the screensaver) is on: it still projects.
    The launcher is HOME: asked each time, it follows a change of launcher."""
    # asleep, no activity is resumed: the last grep finds nothing and fails, so the shell
    # exits 0 whatever it finds (and grep -m1 closing the pipe early is not an error either)
    out = adb(projector, "shell", "dumpsys power 2>/dev/null | grep -m1 mWakefulness=; "
                                  "dumpsys activity activities 2>/dev/null | grep -m1 topResumedActivity=; "
                                  "cmd package resolve-activity --brief -a android.intent.action.MAIN "
                                  "-c android.intent.category.HOME 2>/dev/null | tail -1; true")
    awake = re.search(r"mWakefulness=(\w+)", out)
    if not awake:
        raise OSError("adb: no power state from the projector")
    if awake.group(1) == "Dreaming":
        return True, SCREENSAVER
    app = re.search(r"topResumedActivity=\S*\{\S+ u\d+ ([\w.]+)/", out)
    home = re.search(r"^([\w.]+)/\S+$", out, re.M)
    app = app and app.group(1)
    return awake.group(1) == "Awake", HOME if app and home and app == home.group(1) else app


def projector_seen(pid: str, on: bool | None, app: str | None, error: str | None) -> None:
    """Keeps what the last look found, publishes what changed, and moves the screen when the
    projector turns on or off, whoever turned it (Home app, its own remote, the dashboard)."""
    app = app if on else None
    before, changed = _remember(pid, on, app, error)
    if error and changed:
        log.warning("%s: %s", pid, error)
    if changed and on is not None:
        _publish_projector(pid, on, app)
    if on is not None and PROJECTOR_BY_ID[pid].get("cover") in COVER_BY_ID:
        _screen_follows(pid, before, on)


def heartbeat(pid: str, on: bool, app: str | None, host: str) -> None:
    """The projector's launcher says how it is, every few seconds and at each change: on or off, and
    the app in front in the hub's own words (home, screensaver or a package). From another address
    than adb's, the Cast server there is asked whether the projector moved (see _came_from)."""
    with lock:
        heartbeats[pid] = time.monotonic()
        restarting = state["projectors"][pid]["restarting"]
    if not restarting:  # a restart is no turning off and on: the screen stays, as for the watch
        projector_seen(pid, on, app if on else None, None)
    if host != PROJECTOR_BY_ID[pid]["adb"].rsplit(":", 1)[0]:
        threading.Thread(target=_came_from, args=(pid, host), daemon=True, name=f"moved-{pid}").start()


def beating(pid: str) -> bool:
    """Whether the launcher's last heartbeat is fresh enough to stand for a look."""
    with lock:
        return time.monotonic() - heartbeats.get(pid, float("-inf")) < HEARTBEAT_FOR


def linked(pid: str) -> bool:
    """Whether the launcher can take an order now: its stream of orders open, the projector awake and beating."""
    with lock:
        ready = pid in links and state["projectors"][pid]["on"] is True
    return ready and beating(pid)


def _via_launcher(pid: str, key: str | None, app: str | None, tap: tuple[float, float] | None) -> bool:
    """Hands the order to the launcher when it is linked and knows it: a key of LAUNCHER_KEYS, an app to
    open (home included) or a tap. Whether it did; otherwise adb takes it."""
    if not (key or app or tap) or (key and key not in LAUNCHER_KEYS) or not linked(pid):
        return False
    order = {"key": key} if key else {"app": app} if app else {"tap": list(tap)}
    with lock:
        link = links.get(pid)
    if link is None:
        return False
    link.put(order)
    return True


def _remember(pid: str, on: bool | None, app: str | None, error: str | None) -> tuple[bool | None, bool]:
    """Keeps what the look found: the last known state before it, and whether it changed."""
    with lock:
        p = state["projectors"][pid]
        before, changed = p["known"], (p["on"], p["app"]) != (on, app)
        p.update(on=on, app=app, error=error)
        if on is not None:
            p["known"] = on
        if changed and on is not None:
            p["at"] = now()
    return before, changed


def _publish_projector(pid: str, on: bool, app: str | None) -> None:
    sock = conn
    if sock is None:
        return
    try:
        publish(sock, f"bifrost/projector/{pid}/state", "ON" if on else "OFF", retain=True)
        publish(sock, f"bifrost/projector/{pid}/app", app or "", retain=True)
    except OSError as e:
        log.warning("%s: %s", pid, e)


def _screen_follows(pid: str, before: bool | None, on: bool) -> None:
    """Down when the projector turns on, up a while after it turned off."""
    cover = PROJECTOR_BY_ID[pid]["cover"]
    if before is not None and on != before:
        log.info("%s turned %s", pid, "on" if on else "off")
        if on:
            _cancel_close(pid)
            move(cover, 100)
            _focus_later(pid)
        else:
            _close_later(pid)
    elif before is None:  # the first look since the hub (re)started: a move may have been lost
        with lock:
            pos = _position(cover)
        if not on and pos != 0:
            _close_later(pid)
        elif on and pos == 0:  # turned on while the hub was away, or could not reach it
            log.info("%s on at the first look, the screen rolled up: it comes down", pid)
            move(cover, 100)
            _focus_later(pid)


close_timers: dict[str, threading.Timer] = {}


def _cancel_close(pid: str) -> None:
    with lock:
        timer = close_timers.pop(pid, None)
        state["projectors"][pid]["closes_at"] = None
    if timer:
        timer.cancel()
        log.info("%s back on: the screen stays", pid)


def _close_later(pid: str) -> None:
    delay = PROJECTOR_BY_ID[pid].get("close_after", CLOSE_AFTER)

    def close():
        with lock:
            if close_timers.get(pid) is not timer or state["projectors"][pid]["known"] is not False:
                return
            del close_timers[pid]
            state["projectors"][pid]["closes_at"] = None
        log.info("%s off for %s s: the screen goes up", pid, delay)
        move(PROJECTOR_BY_ID[pid]["cover"], 0)

    timer = threading.Timer(delay, close)
    timer.daemon = True
    with lock:
        if old := close_timers.get(pid):
            old.cancel()
        close_timers[pid] = timer
        state["projectors"][pid]["closes_at"] = time.time() + delay
    timer.start()


def _focus_later(pid: str) -> None:
    """The projector focuses on its own as it wakes, before the screen is down: it measures the
    wall, or the screen on its way. Once the screen had the time to come down, focus again."""
    cfg = PROJECTOR_BY_ID[pid]
    if "focus" not in cfg:
        return

    def focus():
        with lock:
            if state["projectors"][pid]["known"] is not True:
                return
        projector_command(pid, focus=True)

    timer = threading.Timer(COVER_BY_ID[cfg["cover"]].get("open_time", 0) + 2, focus)
    timer.daemon = True
    timer.start()


def reconnect(projector: dict) -> None:
    """Drops the connection and opens a new one. Asleep for long, the projector leaves adb a dead
    connection ("offline", or no answer) that a plain connect keeps ("already connected")."""
    for cmd in ("disconnect", "connect"):
        try:
            subprocess.run([ADB, cmd, projector["adb"]], capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass


def _load_whereabouts() -> dict[str, dict]:
    """The whereabouts file, for the projectors of outlets.toml. Missing or unreadable, none."""
    try:
        data = json.loads(WHEREABOUTS_FILE.read_text())
    except (OSError, ValueError):
        return {}
    return {pid: w for pid, w in data.items() if pid in PROJECTOR_BY_ID and isinstance(w, dict)}


whereabouts = _load_whereabouts()
for _pid, _w in whereabouts.items():
    if _w.get("adb"):
        PROJECTOR_BY_ID[_pid]["adb"] = _w["adb"]
searches: dict[str, tuple[float, str]] = {}  # the last search of the network: when, what it found
learned_at: dict[str, float] = {}


def _save_whereabouts() -> None:
    """Writes the whereabouts file, whole. Under lock."""
    WHEREABOUTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = WHEREABOUTS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(whereabouts, indent=1))
    tmp.replace(WHEREABOUTS_FILE)


def cast_info(host: str) -> dict | None:
    """What the Cast server at host says of itself (name, ssdp_udn...), None when nobody answers."""
    try:
        with urllib.request.urlopen(f"http://{host}:{CAST_PORT}/setup/eureka_info", timeout=CAST_TIMEOUT) as r:
            info = json.loads(r.read())
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) else None


def _is_it(pid: str, info: dict | None) -> bool:
    """Whether a Cast server is this projector: by its id once known, by its name before."""
    if not info:
        return False
    with lock:
        udn = whereabouts.get(pid, {}).get("udn")
    if udn:
        return info.get("ssdp_udn") == udn
    cfg = PROJECTOR_BY_ID[pid]
    return info.get("name") == cfg.get("cast", cfg["name"])


def learn(pid: str) -> None:
    """Once adb answers at an address, keeps it, with the Cast id of what answers there."""
    projector = PROJECTOR_BY_ID[pid]
    with lock:
        w = whereabouts.setdefault(pid, {})
        if w.get("adb") == projector["adb"] and w.get("udn"):
            return
        searches.pop(pid, None)
        if time.time() - learned_at.get(pid, 0) < SEARCH_EVERY:  # no Cast server there: not each look
            return
        learned_at[pid] = time.time()
    info = cast_info(projector["adb"].rsplit(":", 1)[0])
    with lock:
        w["adb"] = projector["adb"]
        if info and info.get("ssdp_udn"):
            w["udn"] = info["ssdp_udn"]
        _save_whereabouts()


def search(pid: str) -> str:
    """Out of reach: asks every address of the projector's network which one it is now, at most every
    SEARCH_EVERY s. Found elsewhere, adb goes there. Returns what the last search found, for the error."""
    with lock:
        at, found = searches.get(pid, (0.0, ""))
    if time.time() - at < SEARCH_EVERY:
        return found
    found = _search(pid)
    with lock:
        searches[pid] = (time.time(), found)
    return found


def _search(pid: str) -> str:
    projector = PROJECTOR_BY_ID[pid]
    host, port = projector["adb"].rsplit(":", 1)
    if _is_it(pid, cast_info(host)):
        return "on the network, but its adb does not answer: network debugging off and on again"
    hosts = [str(h) for h in ipaddress.ip_network(f"{host}/24", strict=False).hosts() if str(h) != host]
    with concurrent.futures.ThreadPoolExecutor(SEARCHERS) as pool:
        found = next((h for h, info in zip(hosts, pool.map(cast_info, hosts)) if _is_it(pid, info)), None)
    if not found:
        return "nowhere on the network: off at the plug, or asleep"
    _moved(pid, found, "found at")
    return f"moved to {found}"


def _came_from(pid: str, host: str) -> None:
    """A heartbeat came from another address than adb's: the Cast server there says whether it is the
    projector, moved, or not (behind Docker, a beat may come from the host's own address). Each
    address is asked at most every SEARCH_EVERY s, not at each beat."""
    with lock:
        at, asked = senders.get(pid, (0.0, ""))
        if asked == host and time.time() - at < SEARCH_EVERY:
            return
        senders[pid] = (time.time(), host)
    if _is_it(pid, cast_info(host)):
        _moved(pid, host, "heard from")


def _moved(pid: str, host: str, how: str) -> None:
    """adb goes to host from now on, on a new connection, and the file keeps the address."""
    projector = PROJECTOR_BY_ID[pid]
    projector["adb"] = f"{host}:{projector['adb'].rsplit(':', 1)[1]}"
    with lock:
        whereabouts.setdefault(pid, {})["adb"] = projector["adb"]
        _save_whereabouts()
    log.info("%s %s %s, adb goes there", pid, how, host)
    reconnect(projector)


def watch(pid: str) -> None:
    while True:
        _watch_once(pid)
        pokes[pid].wait(_next_look(pid))
        pokes[pid].clear()


def _watch_once(pid: str) -> None:
    """One look at the projector over adb, unless it restarts (no turning off and on: the screen
    stays, HomeKit sees nothing) or its launcher's beats are fresh (they say it all, no adb meanwhile)."""
    with lock:
        restarting = state["projectors"][pid]["restarting"]
    if restarting or beating(pid):
        return
    try:
        on, app = look(PROJECTOR_BY_ID[pid])
        projector_seen(pid, on, app, None)
        learn(pid)
    except OSError as e:
        found = search(pid)
        projector_seen(pid, None, None, f"{e} ({found})" if found else str(e))


def look(projector: dict) -> tuple[bool, str | None]:
    """probe, once more after a new connection when it fails: the hub just (re)started has none yet,
    and asleep for long, the projector leaves adb a dead one. Raises OSError when both fail."""
    with adb_locks[projector["id"]]:
        try:
            return probe(projector)
        except OSError:
            reconnect(projector)
            return probe(projector)


def _next_look(pid: str) -> int:
    """Seconds to the next look: often only while the last one found it on. Asleep, or out of reach
    (asleep too, or unplugged), rarely: an order wakes the watch anyway."""
    with lock:
        on = state["projectors"][pid]["on"]
    return PROJECTOR_POLL if on else ASLEEP_POLL


def checkup(pid: str, when: datetime) -> None:
    """Keeps the projector in health. With 2 GB for Google TV and the apps it starts by itself, it
    runs short of memory after a few days; Android then kills the vital process (the one that drives
    the light and the lens) and the picture is gone for good, the projector still on: only a restart
    brings it back. So, every CHECKUP_EVERY s:
      - short of memory: kill the apps left in the background (am kill-all spares what is shown);
      - the vital process killed since the last checkup: the same, and a restart as soon as nobody
        watches (off, the launcher or the screensaver in front);
      - from reboot_at and for NIGHT_WINDOW, once a day: a restart, nobody watching.
    Asleep, it is left alone: no adb, no restart (woken up all night, the suspect when it hangs as it turns on).
    No two restarts for health within RESTART_GAP s, whatever happens."""
    cfg = PROJECTOR_BY_ID[pid]
    with lock:
        p = state["projectors"][pid]
        if p["restarting"] or not p["on"]:  # unreachable: the watch deals with it; asleep: let it sleep
            return
        idle = p["app"] in (HOME, SCREENSAVER)
    vital = cfg.get("vital")
    memory, uptime, pids = _health(pid, cfg, vital)
    with lock:
        p["memory"] = memory
        clean = _vital_killed(pid, p, vital, pids)
        _nightly(pid, when, uptime, idle)
        due = p["due"] if idle and time.monotonic() - last_restart[pid] >= RESTART_GAP else None
    _care(pid, cfg, memory, due, clean)


def _health(pid: str, cfg: dict, vital: str | None) -> tuple[int, int, str | None]:
    """MB available, seconds up, and the vital process's pids (None when there is no vital process).
    Once more after a new connection when it fails: while the launcher beats, the watch leaves adb
    alone, so nobody else mends a dead connection and the checkup would stay blind for days."""
    cmd = "grep MemAvailable /proc/meminfo; cat /proc/uptime" + (f"; echo vital=$(pidof {vital})" if vital else "")
    with adb_locks[pid]:
        try:
            out = adb(cfg, "shell", cmd)
        except OSError:
            reconnect(cfg)
            out = adb(cfg, "shell", cmd)
    memory = re.search(r"MemAvailable:\s+(\d+)", out)
    uptime = re.search(r"^(\d+)", out, re.M)
    if not memory or not uptime:
        raise OSError("adb: no memory nor uptime from the projector")
    pids = re.search(r"^vital=(.*)$", out, re.M)
    return int(memory.group(1)) // 1024, int(uptime.group(1)), pids and pids.group(1).strip()


def _vital_killed(pid: str, p: dict, vital: str | None, pids: str | None) -> bool:
    """Whether the vital process died since the last checkup: a restart is then due. Under lock."""
    if not vital:
        return False
    killed = bool(vitals[pid]) and pids != vitals[pid]
    if killed:
        p["vital_deaths"] += 1
        p["due"] = p["due"] or f"{vital} was killed"
        log.warning("%s: %s was killed (pid %s, now %s), %d MB available", pid, vital, vitals[pid], pids or "none",
                    p["memory"])
    vitals[pid] = pids or None
    return killed


def _nightly(pid: str, when: datetime, uptime: int, idle: bool) -> None:
    """From reboot_at and for NIGHT_WINDOW, once a day, nobody watching: a restart is due. Under lock."""
    p = state["projectors"][pid]
    if not (at := PROJECTOR_BY_ID[pid].get("reboot_at")):
        return
    start = when.replace(hour=int(at[:2]), minute=int(at[3:]), second=0, microsecond=0)
    if (0 <= (when - start).total_seconds() < NIGHT_WINDOW and nights[pid] != when.date()
            and uptime >= MIN_UPTIME and idle):
        nights[pid] = when.date()
        p["due"] = p["due"] or "nightly"


def _care(pid: str, cfg: dict, memory: int, due: str | None, clean: bool) -> None:
    """The restart when one is due, else the apps in the background killed when needed."""
    if memory < MEMORY_FLOOR:
        log.warning("%s: %d MB available", pid, memory)
        clean = True
    if due:
        reboot(pid, due)
    elif clean:
        with adb_locks[pid]:
            adb(cfg, "shell", "am kill-all")
        log.info("%s: the apps in the background killed", pid)


def guard(pid: str) -> None:
    while True:
        time.sleep(CHECKUP_EVERY)
        try:
            checkup(pid, datetime.now())
        except OSError as e:
            log.warning("%s: checkup: %s", pid, e)


def reboot(pid: str, reason: str) -> None:
    """adb reboot, then wait until it is back and put it to sleep again if it was off: it wakes up
    from a restart. The watch stays out of it meanwhile."""
    cfg = PROJECTOR_BY_ID[pid]
    with lock:
        p = state["projectors"][pid]
        if p["restarting"]:
            return
        asleep = p["known"] is False
        p.update(restarting=True, due=None)
        last_restart[pid] = time.monotonic()
    log.warning("%s: restarting (%s)", pid, reason)
    try:
        with adb_locks[pid]:
            try:
                adb(cfg, "reboot")
            except OSError as e:  # the connection may drop before adb hears back
                log.info("%s: adb reboot: %s", pid, e)
        time.sleep(RESTART_SETTLE)
        deadline = time.monotonic() + RESTART_FOR
        while True:
            try:
                with adb_locks[pid]:
                    if adb(cfg, "shell", "getprop sys.boot_completed").strip() == "1":
                        break
            except OSError:
                reconnect(cfg)
            if time.monotonic() >= deadline:
                raise OSError(f"not back after {RESTART_FOR} s")
            time.sleep(WAKE_RETRY)
        if asleep:
            with adb_locks[pid]:
                adb(cfg, "shell", "input keyevent KEYCODE_SLEEP")
        log.info("%s: back from the restart", pid)
    except OSError as e:
        log.warning("%s: restart: %s", pid, e)
    finally:
        with lock:
            vitals[pid] = None  # a new one, with a new pid
            p.update(restarting=False, restarted_at=now(), restart_reason=reason)
        pokes[pid].set()


def screen_size(projector: dict) -> tuple[int, int]:
    """The size taps are given in: the override when the projector renders below its panel."""
    out = adb(projector, "shell", "wm size")
    sizes = dict(re.findall(r"(Physical|Override) size: (\d+x\d+)", out))
    size = sizes.get("Override") or sizes.get("Physical")
    if not size:
        raise OSError("adb: no screen size from the projector")
    w, h = size.split("x")
    return int(w), int(h)


def projector_command(pid: str, on: bool | None = None, key: str | None = None, app: str | None = None,
                      tap: tuple[float, float] | None = None, focus: bool = False, restart: bool = False,
                      close: list[str] | None = None) -> None:
    """Runs one order in the background (adb takes a second or two), then looks again.
    focus: the lens focuses again, as after the screen came down; restart: adb reboot, back asleep if it was;
    close: those apps stopped, as from the settings' Force stop, but the ones the projector needs.
    key, app and close must have passed KEY_RE and PACKAGE_RE (or be HOME): they end up in a shell command."""
    projector = PROJECTOR_BY_ID[pid]

    with lock:
        if on is not None or app:
            orders[pid] += 1
        order = orders[pid]

    def power() -> None:
        """WAKEUP or SLEEP until the projector takes it, for WAKE_FOR at most: asleep for long, its
        Wi-Fi lets adb through only now and then. A newer order ends the tries."""
        deadline, tries = time.monotonic() + WAKE_FOR, 0
        while True:
            try:
                with adb_locks[pid]:  # SLEEP and WAKEUP, not POWER: sending one twice is harmless
                    adb(projector, "shell", f"input keyevent KEYCODE_{'WAKEUP' if on or app else 'SLEEP'}")
                return
            except OSError as e:
                if time.monotonic() + WAKE_RETRY >= deadline or orders[pid] != order:
                    raise
                if not tries:
                    log.info("%s: %s, trying again for %d s", pid, e, WAKE_FOR)
                tries += 1
                reconnect(projector)
                time.sleep(WAKE_RETRY)
                if orders[pid] != order:
                    raise OSError("a newer order came") from e

    def run():
        if restart:
            return reboot(pid, "asked")
        if _launcher_takes(pid, on, key, app, tap, focus, close):
            return
        try:
            if on is not None or app:
                power()
            with adb_locks[pid]:
                _order(projector, key, app, tap, focus)
                if close:
                    _close(projector, close)
            if not tap:  # a tap is no news
                log.info("%s -> %s", pid, _told(on, key, app, focus, close))
        except OSError as e:
            log.warning("%s: %s", pid, e)
        pokes[pid].set()
    threading.Thread(target=run, daemon=True, name=f"projector-{pid}").start()


def _launcher_takes(pid: str, on: bool | None, key: str | None, app: str | None, tap: tuple[float, float] | None,
                    focus: bool, close: list[str] | None) -> bool:
    """Whether the launcher took the order instead of adb (see _via_launcher): a key, an app or a tap
    alone, never on, off, focus or close. A stream the launcher left without a word is noticed at
    the next keepalive: an order handed to it meanwhile is lost."""
    if focus or close or on is not None or not _via_launcher(pid, key, app, tap):
        return False
    if not tap:
        log.info("%s -> %s, by its launcher", pid, key or app)
    return True


def _told(on: bool | None, key: str | None, app: str | None, focus: bool, close: list[str] | None) -> str:
    """The order, for the log."""
    return "ON" if on else "OFF" if on is False else "focus" if focus else "close" if close else key or app


def _order(projector: dict, key: str | None, app: str | None, tap: tuple[float, float] | None, focus: bool) -> None:
    """The adb commands of one order, the projector awake. Under its adb lock."""
    if focus:
        if "focus" not in projector:
            raise OSError("no focus action for this projector")
        adb(projector, "shell", f"am broadcast -a {projector['focus']}")
    if tap:
        w, h = screen_size(projector)
        adb(projector, "shell", f"input tap {round(tap[0] * (w - 1))} {round(tap[1] * (h - 1))}")
    if key or app == HOME:
        adb(projector, "shell", f"input keyevent KEYCODE_{key or 'HOME'}")
    elif app:
        adb(projector, "shell", f"monkey -p {app} -c android.intent.category.LEANBACK_LAUNCHER 1")


def closable(projector: dict, packages: list[str]) -> list[str]:
    """The apps of packages that may be stopped: neither the vital process nor one the projector
    keeps (keep: the beginnings of their names, its maker's apps and services)."""
    kept = tuple(projector.get("keep", ()))
    return [p for p in dict.fromkeys(packages) if p != projector.get("vital") and not p.startswith(kept)]


def _close(projector: dict, packages: list[str]) -> None:
    """Stops those apps, in one adb command (am force-stop: their processes, services and alarms).
    Under its adb lock."""
    if apps := closable(projector, packages):
        adb(projector, "shell", "; ".join(f"am force-stop {p}" for p in apps))


def split_jpegs(buf: bytes) -> tuple[list[bytes], bytes]:
    """The whole JPEGs at the start of buf, and what is left. FF D9 ends a JPEG and appears nowhere
    else in one (the coded data escapes FF bytes)."""
    frames = []
    while (end := buf.find(b"\xff\xd9")) != -1:
        start = buf.find(b"\xff\xd8")
        if 0 <= start < end:
            frames.append(buf[start:end + 2])
        buf = buf[end + 2:]
    return frames, buf


class Mirror:
    """What the projector shows, while someone watches: the scrcpy server on the projector streams
    H.264 through an adb forward, ffmpeg turns it into JPEGs, the viewers get the latest one.
    The first viewer starts it, it stops MIRROR_LINGER s after the last one left."""

    def __init__(self, projector: dict, port: int):
        self.projector, self.port = projector, port
        self.cond = threading.Condition()
        self.frame, self.seq, self.viewers, self.idle_since = None, 0, 0, 0.0
        self.running, self.error, self.procs, self.sock, self.said = False, None, [], None, collections.deque(maxlen=5)

    def watch(self):
        """The JPEGs as they come, the latest one first, the same one again every MIRROR_REPEAT s while
        the screen stays still: that is how the server learns a viewer left. Ends when the mirror stops."""
        with self.cond:
            self.viewers += 1
            if not self.running:
                self.running, self.error, self.frame, self.seq = True, None, None, 0
                threading.Thread(target=self._run, daemon=True, name=f"mirror-{self.projector['id']}").start()
        try:
            seen = 0
            while True:
                with self.cond:
                    self.cond.wait_for(lambda: self.seq != seen or not self.running,
                                       timeout=MIRROR_REPEAT if seen else MIRROR_START)
                    if not self.running or self.seq == seen == 0:  # stopped, or no first picture in time
                        raise OSError(self.error or (self.said[-1] if self.said else "the projector sends no picture"))
                    seen, frame = self.seq, self.frame
                yield frame
        finally:
            with self.cond:
                self.viewers -= 1
                self.idle_since = time.monotonic()

    def _stop(self, error: str | None = None) -> None:
        with self.cond:
            if error and not self.error:
                self.error = error
        for proc in self.procs:
            if proc.poll() is None:
                proc.kill()
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass

    def _connect(self, server: subprocess.Popen) -> tuple[socket.socket, bytes]:
        """The forward takes connections before the server listens, and drops them: try until it sends."""
        deadline = time.monotonic() + MIRROR_START
        while time.monotonic() < deadline:
            if server.poll() is not None:
                time.sleep(0.2)  # its last words reach self.said
                raise OSError(self.said[-1] if self.said else f"scrcpy: server exit {server.returncode}")
            try:
                sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
                first = sock.recv(65536)
                if first:
                    sock.settimeout(None)
                    return sock, first
                sock.close()
            except OSError:
                pass
            time.sleep(0.3)
        raise OSError("scrcpy: the server did not start")

    def _run(self) -> None:
        projector, jar = self.projector, "/data/local/tmp/bifrost-scrcpy.jar"
        self.procs, self.sock, self.said = [], None, collections.deque(maxlen=5)
        scid = f"{random.getrandbits(31):08x}"  # its own socket name: a server left over cannot take it
        try:
            with adb_locks[projector["id"]]:
                adb(projector, "push", SCRCPY_SERVER, jar)
                adb(projector, "forward", f"tcp:{self.port}", f"localabstract:scrcpy_{scid}")
            server = subprocess.Popen(
                [ADB, "-s", projector["adb"], "shell", f"CLASSPATH={jar} app_process / com.genymobile.scrcpy.Server "
                 f"{SCRCPY_VERSION} scid={scid} tunnel_forward=true audio=false control=false cleanup=false raw_stream=true "
                 f"max_size={MIRROR_SIZE} max_fps={MIRROR_FPS} video_bit_rate=4000000"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            self.procs.append(server)
            threading.Thread(target=self._listen, args=(server, "scrcpy"), daemon=True).start()
            self.sock, first = self._connect(server)
            ffmpeg = subprocess.Popen(
                [FFMPEG, *TO_MJPEG],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.procs.append(ffmpeg)
            threading.Thread(target=self._listen, args=(ffmpeg, "ffmpeg"), daemon=True).start()
            threading.Thread(target=self._pump, args=(self.sock, first, ffmpeg), daemon=True).start()
            threading.Thread(target=self._linger, daemon=True).start()
            log.info("%s: mirroring the screen", projector["id"])
            buf = b""
            while chunk := ffmpeg.stdout.read1(65536):
                frames, buf = split_jpegs(buf + chunk)
                if frames:
                    with self.cond:
                        self.frame, self.seq = frames[-1], self.seq + 1
                        self.cond.notify_all()
        except (OSError, subprocess.SubprocessError) as e:
            self._stop(str(e))
            log.warning("%s: mirror: %s", projector["id"], e)
        finally:
            self._stop()
            for proc in self.procs:  # no zombie, no pipe left open
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                for pipe in (proc.stdin, proc.stdout, proc.stderr):
                    if pipe:
                        try:
                            pipe.close()
                        except OSError:
                            pass
            try:
                subprocess.run([ADB, "-s", projector["adb"], "forward", "--remove", f"tcp:{self.port}"],
                               capture_output=True, timeout=10)
            except (OSError, subprocess.SubprocessError):
                pass
            with self.cond:
                self.running = False
                self.cond.notify_all()
            log.info("%s: mirror stopped", projector["id"])

    def _listen(self, proc: subprocess.Popen, name: str) -> None:
        """Keeps the last lines of the scrcpy server or ffmpeg for the errors, and logs them: its pipe
        stays empty, so it never blocks on it."""
        for line in proc.stderr:
            if line := line.decode(errors="replace").strip():
                self.said.append(line)
                log.warning("%s: %s: %s", self.projector["id"], name, line)

    def _pump(self, sock: socket.socket, first: bytes, ffmpeg: subprocess.Popen) -> None:
        """The H.264 from the projector into ffmpeg."""
        try:
            data = first
            while data:
                ffmpeg.stdin.write(data)
                ffmpeg.stdin.flush()
                data = sock.recv(65536)
        except (OSError, ValueError):
            pass
        self._stop()

    def _linger(self) -> None:
        while True:
            time.sleep(1)
            with self.cond:
                if not self.running:
                    return
                if not self.viewers and time.monotonic() - self.idle_since >= MIRROR_LINGER:
                    break
        self._stop()


mirrors = {p["id"]: Mirror(p, MIRROR_PORT + i) for i, p in enumerate(PROJECTORS)}


def on_projector(topic: str, payload: str) -> None:
    parts, value = topic.split("/"), payload.strip()
    pid, cmd = parts[2], "/".join(parts[3:])
    if pid not in PROJECTOR_BY_ID:
        return log.warning("ignored %s (unknown projector)", topic)
    if cmd == "set" and value.upper() in ("ON", "OFF"):
        return projector_command(pid, on=value.upper() == "ON")
    if cmd == "key" and KEY_RE.fullmatch(value.upper()):
        return projector_command(pid, key=value.upper())
    if cmd == "app/set" and (value == HOME or PACKAGE_RE.fullmatch(value)):
        return projector_command(pid, app=value)
    log.warning("ignored %s = %r", topic, payload)


def on_message(sock: socket.socket, topic: str, payload: str, retained: bool = False) -> None:
    parts = topic.split("/")
    if topic.startswith("bifrost/cover/") and len(parts) == 4:
        return on_cover(topic, payload, retained)
    if topic.startswith("bifrost/projector/") and len(parts) in (4, 5):
        if not retained:  # a command left retained by mistake must not replay at each start
            on_projector(topic, payload)
        return
    if topic.startswith("bifrost/outlet/") and len(parts) == 4:
        return on_outlet(sock, topic, payload)
    if topic in ("433/send", "433/receive"):
        payload = payload.split(" ", 1)[0]  # 433/send may carry the pulse length after the code
    if topic == "433/receive":
        received(sock, payload)
    with lock:
        if topic == "433/status":
            state["bridge_seen"] = time.time()
        elif topic in ("433/send", "433/receive"):
            _last_code(topic, payload)


def on_outlet(sock: socket.socket, topic: str, payload: str) -> None:
    _, _, oid, cmd = topic.split("/")
    outlet, value = BY_ID.get(oid), payload.strip().upper()
    if cmd == "set":
        if outlet and value in ("ON", "OFF"):
            switch(sock, outlet, value == "ON")
        else:
            log.warning("ignored %s = %r (unknown outlet or not ON/OFF)", topic, payload)
    elif cmd == "state" and outlet and value in ("ON", "OFF"):
        with lock:
            prev = state["outlets"].get(outlet["id"], {})
            state["outlets"][outlet["id"]] = {"on": value == "ON", "at": prev.get("at")}


def received(sock: socket.socket, code: str) -> None:
    """A code heard on 433/receive: an outlet's state, or the cover's remote unless it is the hub's echo."""
    if code in BY_CODE:
        oid, on = BY_CODE[code]
        with lock:
            state["outlets"][oid] = {"on": on, "at": now()}
        publish(sock, f"bifrost/outlet/{oid}/state", "ON" if on else "OFF", retain=True)
    if code in COVER_CODES:
        cid, key = COVER_CODES[code]
        with lock:
            sent = state["covers"][cid]["sent"].pop(code, 0)
        if time.time() - sent >= ECHO_WINDOW:
            heard(cid, key)


def _last_code(topic: str, code: str) -> None:
    """The last code sent or heard, the bridge's echo of what it sent aside. Under lock."""
    last = state["last_code"]
    echo = (topic == "433/receive" and last and last["via"] == "sent" and last["code"] == code
            and time.time() - last["ts"] < ECHO_WINDOW)
    if not echo:
        state["last_code"] = {"code": code, "via": "sent" if topic == "433/send" else "remote",
                              "at": now(), "ts": time.time()}


def _load_schedules() -> tuple[dict[str, list[dict]], dict[str, str]]:
    """The schedules file: the rules of each outlet, and the key of the last rule applied to each.
    Missing or unreadable, there is no schedule."""
    try:
        data = json.loads(SCHEDULES_FILE.read_text())
    except (OSError, ValueError):
        return {}, {}
    return ({oid: rules for oid, rules in data.get("rules", {}).items() if oid in BY_ID},
            {oid: key for oid, key in data.get("applied", {}).items() if oid in BY_ID})


schedules, applied = _load_schedules()


def save_schedules() -> None:
    """Writes the schedules file, whole. Under lock."""
    SCHEDULES_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SCHEDULES_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"rules": schedules, "applied": applied}, indent=1))
    tmp.replace(SCHEDULES_FILE)


def check_rules(rules) -> list[dict]:
    """An outlet's schedule, tidied: [{"at": "HH:MM", "on": bool, "days": [1-7]}]. Raises ValueError."""
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        raise ValueError
    return [_check_rule(r) for r in rules]


def _check_rule(rule) -> dict:
    if not isinstance(rule, dict) or set(rule) - {"at", "on", "days"} or not isinstance(rule.get("on"), bool) \
            or not isinstance(rule.get("at"), str) or not TIME_RE.fullmatch(rule["at"]):
        raise ValueError
    days = rule.get("days", ALL_DAYS)
    if not isinstance(days, list) or not days or any(type(d) is not int or not 1 <= d <= 7 for d in days):
        raise ValueError
    return {"at": rule["at"], "on": rule["on"], "days": sorted(set(days))}


def _falls(rule: dict, when: datetime, shift: int) -> datetime | None:
    """When the rule falls on the day `shift` days from `when`'s, None when it skips that day."""
    day = (when + timedelta(days=shift)).date()
    if day.isoweekday() not in rule["days"]:
        return None
    hour, minute = map(int, rule["at"].split(":"))
    return datetime.combine(day, daytime(hour, minute))


def due(rules: list[dict], when: datetime) -> tuple[datetime, dict] | None:
    """The rule in force at `when`: the latest one that fell within the last 24 h, with when it fell.
    Two at the same moment: the last of the list."""
    best = None
    for rule in rules:
        for shift in (-1, 0):
            t = _falls(rule, when, shift)
            if t and t <= when and when - t < timedelta(days=1) and (best is None or t >= best[0]):
                best = (t, rule)
    return best


def upcoming(rules: list[dict], when: datetime) -> tuple[datetime, dict] | None:
    """The next rule to fall after `when`, within a week, with when it falls."""
    best = None
    for rule in rules:
        for shift in range(8):
            t = _falls(rule, when, shift)
            if t and t > when:
                if best is None or t < best[0]:
                    best = (t, rule)
                break
    return best


def _rule_key(hit: tuple[datetime, dict]) -> str:
    return f"{hit[0]:%Y-%m-%d %H:%M} {'on' if hit[1]['on'] else 'off'}"


def tick(when: datetime | None = None) -> None:
    """Applies, to every outlet, the rule in force that has not been applied yet: at its time, or
    once the hub is back after missing it. Without the broker, the rules wait for the next tick."""
    when = when or datetime.now()
    with lock:
        hits = {oid: hit for oid, rules in schedules.items() if (hit := due(rules, when)) and applied.get(oid) != _rule_key(hit)}
    sock = conn
    for oid, hit in hits.items():
        if sock is None:
            return
        try:
            switch(sock, BY_ID[oid], hit[1]["on"])
        except OSError as e:
            log.warning("%s: schedule not sent: %s", oid, e)
            return
        log.info("%s: on schedule, the rule of %s", oid, hit[0].strftime("%H:%M"))
        with lock:
            applied[oid] = _rule_key(hit)
            save_schedules()


def set_schedule(oid: str, rules: list[dict]) -> None:
    """Replaces the outlet's rules and applies the one in force right away, if any."""
    with lock:
        if rules:
            schedules[oid] = rules
        else:
            schedules.pop(oid, None)
        save_schedules()
    tick()


class Refused(Exception):
    """An edit of the outlets the hub turns down: the HTTP status and why."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _check_name(name, oid: str | None = None) -> str:
    """The name, trimmed, if no other outlet, cover or projector has it: Homebridge tells its
    accessories apart by name. Raises Refused otherwise. Under lock."""
    if not isinstance(name, str) or not 0 < len(name := name.strip()) <= MAX_NAME or not name.isprintable():
        raise Refused(400, f"a name of 1 to {MAX_NAME} characters")
    others = [o for o in OUTLETS if o["id"] != oid] + COVERS + PROJECTORS
    if any(d["name"].casefold() == name.casefold() for d in others):
        raise Refused(409, f"{name} is taken")
    return name


def _check_codes(on, off) -> tuple[str, str]:
    """Two new decimal codes, ON then OFF. Raises Refused otherwise. Under lock."""
    if not all(isinstance(c, str) and CODE_RE.fullmatch(c) for c in (on, off)) or on == off:
        raise Refused(400, "two different decimal codes, ON and OFF (make sniff)")
    for code in (on, off):
        if code in BY_CODE or code in COVER_CODES:
            raise Refused(409, f"code {code} already switches {BY_CODE.get(code, COVER_CODES.get(code))[0]}")
    return on, off


def _free_id(name: str) -> str:
    """An id for the topics, from the name: "Néon basket" -> neon-basket, neon-basket-2... Under lock."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:30] or "outlet"
    oid, n = base, 2
    while oid in BY_ID:
        oid, n = f"{base}-{n}", n + 1
    return oid


def _commit() -> None:
    """Writes the edits file, whole, and the outlets follow. Homebridge does not have it yet. Under lock."""
    EDITS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = EDITS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(edits, indent=1, ensure_ascii=False))
    tmp.replace(EDITS_FILE)
    _index(edits)
    POST_KINDS["outlets"] = BY_ID
    homekit["edits"] += 1


def add_outlet(body: dict) -> dict:
    """{"name", "on", "off"}: a new outlet, with the codes of its remote's buttons."""
    if not isinstance(body, dict) or set(body) != {"name", "on", "off"}:
        raise Refused(400, 'expected {"name": "Lamp", "on": "<code>", "off": "<code>"}')
    with lock:
        name = _check_name(body["name"])
        on, off = _check_codes(body["on"], body["off"])
        outlet = {"id": _free_id(name), "name": name, "on": on, "off": off}
        edits["added"].append(outlet)
        _commit()
    log.info("%s: added as %s", outlet["id"], name)
    return {"id": outlet["id"], "name": name}


def rename_outlet(oid: str, body: dict) -> dict:
    """{"name"}: the outlet's new name. Its id, so its topics and schedule, stay."""
    if not isinstance(body, dict) or set(body) != {"name"}:
        raise Refused(400, 'expected {"name": "Lamp"}')
    with lock:
        name = _check_name(body["name"], oid)
        if name != BY_ID[oid]["name"]:
            added = next((o for o in edits["added"] if o["id"] == oid), None)
            if added:
                added["name"] = name
            elif name == next(o["name"] for o in TOML_OUTLETS if o["id"] == oid):
                edits["names"].pop(oid, None)
            else:
                edits["names"][oid] = name
            _commit()
    log.info("%s: named %s", oid, name)
    return {"id": oid, "name": name}


def remove_outlet(oid: str) -> dict:
    """Removes an outlet added from the dashboard, its schedule with it. outlets.toml's stay."""
    with lock:
        if not any(o["id"] == oid for o in edits["added"]):
            raise Refused(409, f"{oid} comes from outlets.toml: remove it there")
        if any(d["outlet"] == oid for d in PRESENCES):
            raise Refused(409, f"{oid} is switched by a presence of outlets.toml")
        edits["added"] = [o for o in edits["added"] if o["id"] != oid]
        _commit()
        state["outlets"].pop(oid, None)
        if schedules.pop(oid, None) is not None or applied.pop(oid, None) is not None:
            save_schedules()
    log.info("%s: removed", oid)
    return {"id": oid, "removed": True}


# ---------- Homebridge: the outlets as accessories, through the Homebridge UI's API ----------
# edits: changes to the outlets so far, synced: how many Homebridge has (None: some, maybe not all).
# A start with dashboard edits does not know whether the deploy's config has them.
homekit = {"edits": 0, "synced": None if edits["added"] or edits["names"] else 0,
           "syncing": False, "error": None, "at": None}
hb_lock = threading.Lock()  # one sync at a time


def outlet_accessory(outlet: dict) -> dict:
    """The outlet's mqttthing accessory, as render.py makes it from outlets.toml."""
    return {"accessory": "mqttthing", "url": "mqtt://127.0.0.1:1883", "username": USER, "password": PASS,
            "type": "outlet", "name": outlet["name"],
            "topics": {"setOn": f"bifrost/outlet/{outlet['id']}/set", "getOn": f"bifrost/outlet/{outlet['id']}/state"},
            "onValue": "ON", "offValue": "OFF"}


def _is_outlet(accessory: dict) -> bool:
    return (accessory.get("accessory") == "mqttthing" and accessory.get("type") == "outlet"
            and str(accessory.get("topics", {}).get("setOn", "")).startswith("bifrost/outlet/"))


def homebridge_config(config: dict, outlets: list[dict]) -> dict:
    """Homebridge's config with these outlets in place of those it has, where the first one was;
    everything else as it is."""
    accessories = config.get("accessories", [])
    first = next((i for i, a in enumerate(accessories) if _is_outlet(a)), 0)
    before = [a for a in accessories[:first] if not _is_outlet(a)]
    after = [a for a in accessories[first:] if not _is_outlet(a)]
    return {**config, "accessories": before + [outlet_accessory(o) for o in outlets] + after}


def _hb(method: str, path: str, token: str | None = None, body: dict | None = None):
    """A call to the Homebridge UI's API, its JSON answer (None if empty)."""
    req = urllib.request.Request(f"http://{HOMEBRIDGE[0]}:{HOMEBRIDGE[1]}/api/{path}", method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=HB_TIMEOUT) as r:
        data = r.read()
    return json.loads(data) if data.strip() else None


def sync_homebridge() -> bool:
    """Gives Homebridge the outlets as they are now, and restarts it when they changed: the Home
    app sees an added or renamed outlet as a new accessory. Whether Homebridge has them."""
    if not hb_lock.acquire(blocking=False):
        return False  # one is on its way
    try:
        with lock:
            outlets, version = list(OUTLETS), homekit["edits"]
            homekit.update(syncing=True)
        error = _push_outlets(outlets)
        with lock:
            homekit.update(syncing=False, error=error)
            if not error:
                homekit.update(synced=version, at=now())
        return not error
    finally:
        hb_lock.release()


def _push_outlets(outlets: list[dict]) -> str | None:
    """Puts the outlets into Homebridge's config. Why it could not, None once done."""
    if not HB_LOGIN["username"]:
        return "no Homebridge login: HB_UI_USER and HB_UI_PASS in .env, then make env and make deploy"
    try:
        token = _hb("POST", "auth/login", body=HB_LOGIN)["access_token"]
        config = _hb("GET", "config-editor", token)
        new = homebridge_config(config, outlets)
        if new != config:
            _hb("POST", "config-editor", token, new)
            _hb("PUT", "server/restart", token)
            log.info("homebridge: %d outlet(s), restarting", len(outlets))
    except urllib.error.HTTPError as e:
        return f"Homebridge said {e.code}" + (": wrong HB_UI_USER or HB_UI_PASS" if e.code == 401 else "")
    except (OSError, ValueError, KeyError, TypeError) as e:
        return f"Homebridge: {e}"
    return None


def homebridge_after_start() -> None:
    """At the start, the dashboard's outlets back into Homebridge: a deploy puts back the config
    of outlets.toml alone. Tries until Homebridge has them, if there is a login to try with."""
    while HB_LOGIN["username"] and homekit["synced"] is None:
        if not sync_homebridge():
            log.warning("homebridge: %s", homekit["error"])
            time.sleep(HB_RETRY)


def seen(did: str, idle: float, at: float | None = None) -> bool:
    """The Mac at the desk was last used `idle` s ago: someone fresh there with nobody seen
    before turns the outlet on. Whether someone is there now."""
    at = time.monotonic() if at is None else at
    with lock:
        p = state["presences"][did]
        p["last"] = at - idle
        if p["present"] or idle >= FRESH:
            return p["present"]
    if _switch_for(did, True):
        with lock:
            p["present"] = True
    return p["present"]


def leave(at: float | None = None) -> None:
    """Turns off the outlet of every presence idle for `away`. Without the broker, the next tick."""
    at = time.monotonic() if at is None else at
    with lock:
        gone = [d["id"] for d in PRESENCES if state["presences"][d["id"]]["present"]
                and at - state["presences"][d["id"]]["last"] >= d.get("away", 900)]
    for did in gone:
        if _switch_for(did, False):
            with lock:
                state["presences"][did]["present"] = False


def _switch_for(did: str, on: bool) -> bool:
    """Switches the presence's outlet. Whether it went out to the broker."""
    sock = conn
    try:
        if sock is None:
            raise OSError("the broker is not connected")
        switch(sock, BY_ID[PRESENCE_BY_ID[did]["outlet"]], on)
    except OSError as e:
        log.warning("%s: %s not sent: %s", did, "ON" if on else "OFF", e)
        return False
    log.info("%s: %s", did, "someone there" if on else "nobody there")
    return True


def schedule_loop() -> None:
    while True:
        try:
            tick()
            leave()
        except Exception:  # noqa: BLE001  a bad tick must not end the schedules
            log.exception("schedule")
        time.sleep(SCHEDULE_TICK)


def listen() -> None:
    global conn
    while True:
        try:
            with socket.create_connection((BROKER, 1883), timeout=45) as sock:
                flags = 0x02 | (0x80 if USER else 0) | (0x40 if PASS else 0)
                body = _str("MQTT") + bytes([4, flags]) + struct.pack("!H", KEEPALIVE) + _str("bifrost-hub")
                body += (_str(USER) if USER else b"") + (_str(PASS) if PASS else b"")
                sock.sendall(_packet(0x10, body))
                kind, ack = _read(sock)
                if kind >> 4 != 2 or ack[1] != 0:
                    raise ConnectionError(f"connection refused (code {ack[1]})")
                topics = ("433/#", "bifrost/outlet/+/set", "bifrost/outlet/+/state", "bifrost/cover/+/set", "bifrost/cover/+/press", "bifrost/cover/+/declare",
                          "bifrost/cover/+/position", "bifrost/cover/+/state", "bifrost/projector/+/set",
                          "bifrost/projector/+/key", "bifrost/projector/+/app/set")
                _send(sock, _packet(0x82, struct.pack("!H", 1) + b"".join(_str(t) + b"\x00" for t in topics)))
                with lock:
                    state["broker"] = True
                conn = sock
                log.info("listening on %s", BROKER)
                while True:
                    try:
                        kind, data = _read(sock)
                    except socket.timeout:
                        kind = 0
                    # The keepalive counts what we send, not what we receive: the bridge's heartbeat
                    # every 10 s keeps the reads busy, so ping on our own silence, not on a read timeout.
                    if time.monotonic() - last_out > KEEPALIVE / 2:
                        _send(sock, b"\xc0\x00")
                    if kind >> 4 == 3:
                        tlen = struct.unpack("!H", data[:2])[0]
                        skip = 2 if (kind >> 1) & 3 else 0  # packet id only for QoS > 0
                        on_message(sock, data[2:2 + tlen].decode(), data[2 + tlen + skip:].decode(errors="replace"),
                                   retained=bool(kind & 1))
        except Exception as e:  # noqa: BLE001 - keep retrying, the broker may restart
            log.warning("broker: %s", e)
        conn = None
        with lock:
            state["broker"] = False
        time.sleep(10)


def homebridge_up() -> bool:
    try:
        socket.create_connection(HOMEBRIDGE, timeout=2).close()
        return True
    except OSError:
        return False


def snapshot() -> dict:
    with lock:
        seen = state["bridge_seen"]
        return {
            "updated_at": now(),
            "broker": state["broker"],
            "homebridge": homebridge_up(),
            "bridge": {"online": bool(seen and time.time() - seen < BRIDGE_TIMEOUT),
                       "last_seen": datetime.fromtimestamp(seen).astimezone().isoformat(timespec="seconds") if seen else None},
            "outlets": [{"id": o["id"], "name": o["name"], **state["outlets"].get(o["id"], {"on": None, "at": None}),
                         "schedule": schedules.get(o["id"], []), "next": _next(o["id"]),
                         "added": o in edits["added"]} for o in OUTLETS],
            # pending: outlets added or renamed that the Home app does not have yet
            "homekit": {"pending": homekit["synced"] != homekit["edits"], "syncing": homekit["syncing"],
                        "error": homekit["error"], "at": homekit["at"]},
            "covers": [{"id": c["id"], "name": c["name"],
                        "position": None if (p := _position(c["id"])) is None else round(p),
                        "moving": {1: "down", -1: "up"}.get(state["covers"][c["id"]]["dir"]),
                        "target": state["covers"][c["id"]]["target"]} for c in COVERS],
            "projectors": [_projector_snapshot(p) for p in PROJECTORS],
            "presences": [_presence(d) for d in PRESENCES],
            "last_code": {k: v for k, v in state["last_code"].items() if k != "ts"} if state["last_code"] else None,
        }


def _projector_snapshot(p: dict) -> dict:
    """One projector for the status: its apps, its state, the seconds since its launcher's last
    heartbeat (None before the first), whether its launcher listens for orders, and when its
    screen goes up. Under lock."""
    s = state["projectors"][p["id"]]
    return {"id": p["id"], "name": p["name"], "cover": p.get("cover"),
            # the launcher first, under its HomeKit name: opening it wakes the projector and sends HOME
            "apps": [{"name": p.get("home", "Home"), "package": HOME},
                     *({"name": n, "package": a} for n, a in p.get("apps", {}).items())],
            **{k: v for k, v in s.items() if k not in ("known", "closes_at")},
            "heartbeat": round(time.monotonic() - heartbeats[p["id"]]) if p["id"] in heartbeats else None,
            "linked": p["id"] in links,  # its stream of orders is open
            "closes_at": datetime.fromtimestamp(s["closes_at"]).astimezone().isoformat(timespec="seconds") if s["closes_at"] else None}


def _presence(d: dict) -> dict:
    """Whether someone is at the desk, and since how long it is idle (s, None before the first word). Under lock."""
    p = state["presences"][d["id"]]
    return {"id": d["id"], "name": d["name"], "outlet": d["outlet"], "present": p["present"],
            "idle": None if p["last"] is None else round(time.monotonic() - p["last"])}


def _next(oid: str) -> dict | None:
    """The outlet's next rule, {"at": when it falls, "on": what it does}, None without one. Under lock."""
    hit = upcoming(schedules.get(oid, []), datetime.now())
    return {"at": hit[0].astimezone().isoformat(timespec="minutes"), "on": hit[1]["on"]} if hit else None


def _is_package(app) -> bool:
    return isinstance(app, str) and bool(PACKAGE_RE.fullmatch(app))


def _is_packages(packages) -> bool:
    return isinstance(packages, list) and 0 < len(packages) <= MAX_CLOSE and all(map(_is_package, packages))


def _is_tap(tap) -> bool:
    return isinstance(tap, list) and len(tap) == 2 and all(type(v) in (int, float) and 0 <= v <= 1 for v in tap)


def _projector_body(body: dict) -> None:
    """One order, of the kinds POST takes for a projector. Raises ValueError otherwise."""
    if len(body) != 1 or not (isinstance(body.get("on"), bool)
                              or isinstance(body.get("key"), str) and KEY_RE.fullmatch(body["key"])
                              or body.get("focus") is True or body.get("restart") is True
                              or body.get("app") == HOME or _is_package(body.get("app")) or _is_tap(body.get("tap"))
                              or _is_packages(body.get("close"))):
        raise ValueError


def _heartbeat_body(body: dict) -> tuple[bool, str | None]:
    """What a heartbeat says: on, and the app in front (home, screensaver, a package or null). Raises ValueError otherwise."""
    on, app = body.get("on"), body.get("app")
    if set(body) != {"on", "app"} or not isinstance(on, bool) or not (app is None or app in (HOME, SCREENSAVER) or _is_package(app)):
        raise ValueError
    return on, app


def _outlet_body(body: dict) -> bool:
    """{"on": true} or {"on": false}: the outlet's new state. Raises otherwise."""
    on = body["on"]
    if not isinstance(on, bool):
        raise ValueError
    return on


def _cover_body(body: dict) -> int | None:
    """The position to move to or to declare, None for a stop or a press. Raises otherwise."""
    if len(body) != 1:
        raise ValueError
    if body.get("stop") is True or body.get("press") in ("up", "down", "stop"):
        return None
    position = body["declare"] if "declare" in body else body["position"]
    if type(position) is not int or not 0 <= position <= 100:
        raise ValueError
    return position


def _presence_body(body: dict) -> float:
    """{"idle": s}: how long the desk's keyboard and mouse have been idle. Raises otherwise."""
    idle = body["idle"]
    if len(body) != 1 or type(idle) not in (int, float) or not 0 <= idle < 10 ** 9:
        raise ValueError
    return idle


POST_KINDS = {"outlets": BY_ID, "covers": COVER_BY_ID, "projectors": PROJECTOR_BY_ID, "presences": PRESENCE_BY_ID}
POST_BODIES = {"outlets": _outlet_body, "covers": _cover_body, "projectors": _projector_body,
               "presences": _presence_body}
NOUNS = {"covers": "cover", "projectors": "projector", "presences": "presence"}
SCHEDULE_EXPECTED = 'expected a list of up to 20 rules {"at": "HH:MM", "on": true, "days": [1-7]} (days: 1 = Monday, all if omitted)'
HEARTBEAT_EXPECTED = 'expected {"on": true, "app": "home" | "screensaver" | "<package>" | null}'
POST_EXPECTED = {"outlets": 'expected {"on": true} or {"on": false}',
                 "covers": 'expected {"position": 0-100}, {"stop": true}, {"press": "up"} or {"declare": 0}',
                 "projectors": 'expected {"on": true}, {"key": "HOME"}, {"app": "<package>"}, {"tap": [0.5, 0.5]}, '
                               '{"focus": true}, {"restart": true} or {"close": ["<package>"]}',
                 "presences": 'expected {"idle": <s since the last key or mouse move>}'}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DASHBOARD_DIR), **kwargs)

    def _json(self, code: int, data: dict, cors: bool = False) -> None:
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/api/status.json", "/health"):
            return self._json(200, snapshot(), cors=True)
        parts = path.strip("/").split("/")
        if len(parts) == 4 and parts[:2] == ["api", "projectors"] and parts[3] in ("screen.mjpg", "orders"):
            if parts[2] not in PROJECTOR_BY_ID:
                return self._json(404, {"error": "unknown projector"})
            return self._mirror(mirrors[parts[2]]) if parts[3] == "screen.mjpg" else self._orders(parts[2])
        return super().do_GET()

    def _orders(self, pid: str) -> None:
        """GET /api/projectors/<id>/orders: the launcher's stream of orders, Server-Sent Events, one
        `data:` per order and a comment every LINK_KEEPALIVE s meanwhile. One launcher per projector:
        a new stream ends the one before. The launcher asleep says nothing: its stream ends only when
        the connection does, or a new one comes."""
        link: queue.Queue = queue.Queue()
        with lock:
            before = links.get(pid)
            links[pid] = link
        if before is not None:
            before.put(None)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        try:
            self._event(b": linked\n\n")
            self._stream_orders(link)
        except OSError:  # the launcher left
            pass
        finally:
            with lock:
                if links.get(pid) is link:
                    del links[pid]
            self.close_connection = True

    def _stream_orders(self, link: queue.Queue) -> None:
        """Each order as it comes, a comment meanwhile, until None: the stream was replaced."""
        while True:
            try:
                order = link.get(timeout=LINK_KEEPALIVE)
            except queue.Empty:
                self._event(b": beat\n\n")
                continue
            if order is None:
                return
            self._event(b"data: %s\n\n" % json.dumps(order).encode())

    def _event(self, data: bytes) -> None:
        self.wfile.write(data)
        self.wfile.flush()

    def _mirror(self, mirror: Mirror) -> None:
        """MJPEG: one JPEG after the other in a never-ending response, which <img> shows as video.
        Each JPEG is followed by the boundary at once: a browser shows a part only once the next
        boundary came. No CORS: another site can show it but not read it."""
        frames = mirror.watch()
        try:
            first = next(frames)  # an error before any byte goes out still gets its status
        except OSError as e:
            frames.close()
            log.warning("%s: no screen for the viewer: %s", mirror.projector["id"], e)
            return self._json(503, {"error": str(e)})
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        try:
            self.wfile.write(b"--frame\r\n")
            for frame in itertools.chain([first], frames):
                self.wfile.write(b"Content-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%b\r\n--frame\r\n"
                                 % (len(frame), frame))
                self.wfile.flush()
        except OSError:  # the viewer left, or the mirror stopped
            pass
        finally:
            frames.close()
            self.close_connection = True

    def do_POST(self):
        # No CORS here, and JSON only: a browser asks first (preflight) before posting JSON to
        # another origin, gets no answer, and gives up. So a web page elsewhere cannot switch.
        parts = self.path.split("?", 1)[0].strip("/").split("/")
        if self._post_aside(parts):
            return
        kind = parts[1] if len(parts) == 3 and parts[0] == "api" else None
        device = POST_KINDS.get(kind, {}).get(parts[2]) if kind else None
        if not device:
            return self._json(404, {"error": f"unknown {NOUNS.get(kind, 'outlet')}"})
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            return self._json(415, {"error": "send JSON"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            value = POST_BODIES[kind](body)
        except (ValueError, KeyError, TypeError, AttributeError):
            return self._json(400, {"error": POST_EXPECTED[kind]})
        if kind == "projectors":  # adb, not the broker
            projector_command(device["id"], **body)
            return self._json(202, {"id": device["id"], **body})
        if kind == "presences":  # told even without the broker: the outlet waits for it
            return self._json(200, {"id": device["id"], "present": seen(device["id"], value)})
        sock = conn
        if sock is None:
            return self._json(503, {"error": "the broker is not connected"})
        if kind == "covers":
            return self._post_cover(device, body, value)
        try:
            switch(sock, device, value)
        except OSError as e:
            return self._json(503, {"error": f"broker: {e}"})
        self._json(202, {"id": device["id"], "on": value})

    def do_PUT(self):
        # PUT /api/outlets/<id>/schedule, the whole schedule. JSON only, as for POST.
        parts = self.path.split("?", 1)[0].strip("/").split("/")
        if len(parts) != 4 or parts[:2] != ["api", "outlets"] or parts[3] != "schedule":
            return self._json(404, {"error": "not found"})
        outlet = BY_ID.get(parts[2])
        if not outlet:
            return self._json(404, {"error": "unknown outlet"})
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            return self._json(415, {"error": "send JSON"})
        try:
            rules = check_rules(json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0))))
        except (ValueError, TypeError):
            return self._json(400, {"error": SCHEDULE_EXPECTED})
        set_schedule(outlet["id"], rules)
        self._json(200, {"id": outlet["id"], "schedule": rules})

    def do_PATCH(self):
        # PATCH /api/outlets/<id> {"name": "Lamp"}: renames the outlet
        if oid := self._outlet():
            self._edit(200, rename_outlet, oid)

    def do_DELETE(self):
        # DELETE /api/outlets/<id>: removes an outlet added from the dashboard. Another site's page
        # cannot: a browser asks first (preflight) before a DELETE elsewhere, and gets no answer
        if oid := self._outlet():
            try:
                self._json(200, remove_outlet(oid))
            except Refused as e:
                self._json(e.status, {"error": str(e)})

    def _outlet(self) -> str | None:
        """The outlet of /api/outlets/<id>; answers 404 without one."""
        parts = self.path.split("?", 1)[0].strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "outlets"] and parts[2] in BY_ID:
            return parts[2]
        self._json(404, {"error": "unknown outlet"})
        return None

    def _is_json(self) -> bool:
        return self.headers.get("Content-Type", "").split(";")[0].strip() == "application/json"

    def _edit(self, status: int, edit, *args) -> None:
        """An outlet added or renamed: edit(*args, body), its answer or why not. JSON only, as for POST."""
        if not self._is_json():
            return self._json(415, {"error": "send JSON"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        except ValueError:
            return self._json(400, {"error": "send JSON"})
        try:
            answer = edit(*args, body)
        except Refused as e:
            return self._json(e.status, {"error": str(e)})
        self._json(status, answer)

    def _post_aside(self, parts: list[str]) -> bool:
        """The POSTs that are no order to a device: an outlet added, Homebridge synced, a heartbeat. Whether one answered."""
        if parts == ["api", "outlets"]:
            self._edit(201, add_outlet)
        elif parts == ["api", "homebridge"]:
            self._sync()
        elif len(parts) == 4 and parts[:2] == ["api", "projectors"] and parts[3] == "heartbeat":
            self._heartbeat(parts[2])
        else:
            return False
        return True

    def _heartbeat(self, pid: str) -> None:
        """POST /api/projectors/<id>/heartbeat {"on": true, "app": "home"}: the projector's launcher says how it is."""
        if pid not in PROJECTOR_BY_ID:
            return self._json(404, {"error": "unknown projector"})
        if not self._is_json():
            return self._json(415, {"error": "send JSON"})
        try:
            on, app = _heartbeat_body(json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0))))
        except (ValueError, TypeError, AttributeError):
            return self._json(400, {"error": HEARTBEAT_EXPECTED})
        heartbeat(pid, on, app, self.client_address[0])
        self._json(200, {"id": pid, "on": on, "app": app})

    def _sync(self) -> None:
        """POST /api/homebridge {}: Homebridge gets the outlets as they are now, the hub tells how in /api/status.json."""
        if not self._is_json():
            return self._json(415, {"error": "send JSON"})
        with lock:
            homekit["syncing"] = True  # the next status already says so
        threading.Thread(target=sync_homebridge, daemon=True, name="homebridge").start()
        self._json(202, {"syncing": True})

    def _post_cover(self, cover: dict, body: dict, position: int | None) -> None:
        if "press" in body:
            press(cover["id"], body["press"])
        elif "declare" in body:
            declare(cover["id"], position)
        else:
            move(cover["id"], position)
        self._json(202, {"id": cover["id"], **body})

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404)
        return None

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    threading.Thread(target=listen, daemon=True, name="mqtt").start()
    threading.Thread(target=schedule_loop, daemon=True, name="schedule").start()
    threading.Thread(target=homebridge_after_start, daemon=True, name="homebridge").start()
    for p in PROJECTORS:
        threading.Thread(target=watch, args=(p["id"],), daemon=True, name=f"watch-{p['id']}").start()
        threading.Thread(target=guard, args=(p["id"],), daemon=True, name=f"guard-{p['id']}").start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
