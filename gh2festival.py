#!/usr/bin/env python3
"""
gh2festival - play Fortnite Festival with a PS2 Guitar Hero guitar on Linux.

Reads the guitar through a PS2->USB adapter (e.g. the 0810:0001 "Twin USB
Joystick" / Dual PSX Adaptor), grabs it so the game doesn't see the raw
joystick, and drives a virtual keyboard:

  * frets + strum  -> lane keys (default D F J K L, Festival's keyboard default)
      - strum while holding frets = hit those lanes
      - keep holding the fret     = sustain
      - let go of the fret        = release
  * star power / select (tilt)    -> overdrive key (default Space)
  * start                         -> Escape (pause)

Usage:
  ./gh2festival.py --calibrate   # once: press each button when asked
  ./gh2festival.py               # run while playing (Ctrl+C to stop)
  ./gh2festival.py --tap         # frets hit notes without strumming
  ./gh2festival.py --debug       # print raw input events
"""

import argparse
import json
import os
import select
import sys
import time

import evdev
from evdev import ecodes as e

CONFIG_PATH = os.path.expanduser("~/.config/gh2festival.json")
ADAPTER_NAMES = ("Twin USB Joystick", "Dual PSX", "PS2")

LANES = ["green", "red", "yellow", "blue", "orange"]
CONTROLS = LANES + ["strum_up", "strum_down", "start", "starpower"]

DEFAULT_OUTPUT = {
    "green": "KEY_D",
    "red": "KEY_F",
    "yellow": "KEY_J",
    "blue": "KEY_K",
    "orange": "KEY_L",
    "starpower": "KEY_SPACE",
    "start": "KEY_ESC",
}

# Best guess for a PS2 GH guitar on a Twin USB adapter; --calibrate replaces it.
# Twin USB buttons: 288 Tri, 289 Circle, 290 Cross, 291 Square, 292 L2,
# 293 R2, 294 L1, 295 R1, 296 Select, 297 Start.
DEFAULT_INPUT = {
    "port": None,
    "green": {"type": "key", "code": 293},
    "red": {"type": "key", "code": 289},
    "yellow": {"type": "key", "code": 288},
    "blue": {"type": "key", "code": 290},
    "orange": {"type": "key", "code": 291},
    "strum_up": {"type": "abs", "code": e.ABS_HAT0Y, "dir": -1, "center": 0, "thresh": 0},
    "strum_down": {"type": "abs", "code": e.ABS_HAT0Y, "dir": 1, "center": 0, "thresh": 0},
    "start": {"type": "key", "code": 297},
    "starpower": {"type": "key", "code": 296},
}

RESTRUM_GAP = 0.012   # s between release and re-press of an already-held lane
EARLY_STRUM = 0.035   # s: a fret pressed this soon after a strum still counts


# ---------------------------------------------------------------- devices

def find_ports():
    """Return the adapter's event devices sorted by event number (port 1, 2)."""
    devs = []
    for path in evdev.list_devices():
        try:
            d = evdev.InputDevice(path)
        except OSError:
            continue
        caps = d.capabilities()
        if any(n.lower() in d.name.lower() for n in ADAPTER_NAMES) and e.EV_ABS in caps:
            devs.append(d)
        else:
            d.close()
    devs.sort(key=lambda d: int(d.path.rsplit("event", 1)[1]))
    return devs


def abs_threshold(dev, code):
    info = dev.absinfo(code)
    span = info.max - info.min
    return 0 if span <= 2 else span * 0.3   # hats: any nonzero; axes: 30% of range


# ---------------------------------------------------------------- calibrate

def calibrate(args):
    ports = find_ports()
    if not ports:
        sys.exit("No PS2 adapter found. Is it plugged in?")
    for d in ports:
        d.grab()
    rest = {}
    for i, d in enumerate(ports):
        for c, info in d.capabilities(absinfo=True).get(e.EV_ABS, []):
            rest[(i, c)] = info.value

    fds = {d.fd: (i, d) for i, d in enumerate(ports)}
    cfg = {"port": None}
    prompts = {
        "green": "GREEN fret", "red": "RED fret", "yellow": "YELLOW fret",
        "blue": "BLUE fret", "orange": "ORANGE fret",
        "strum_up": "STRUM UP", "strum_down": "STRUM DOWN",
        "start": "START", "starpower": "SELECT / star power (or tilt the guitar)",
    }
    print("Calibration: press and release each control when asked.\n"
          "(If the guitar has an ANALOG/mode button, make sure the light is on.)\n")

    def drain():
        end = time.time() + 0.3
        while time.time() < end:
            r, _, _ = select.select(list(fds), [], [], 0.05)
            for fd in r:
                for _ in fds[fd][1].read():
                    pass

    for ctl in CONTROLS:
        print(f"  Press {prompts[ctl]} ... ", end="", flush=True)
        found = None
        while not found:
            r, _, _ = select.select(list(fds), [], [])
            for fd in r:
                i, d = fds[fd]
                if cfg["port"] is not None and i != cfg["port"]:
                    for _ in d.read():
                        pass
                    continue
                for ev in d.read():
                    if ev.type == e.EV_KEY and ev.value == 1:
                        found = (i, {"type": "key", "code": ev.code})
                    elif ev.type == e.EV_ABS:
                        center = rest.get((i, ev.code), 0)
                        th = abs_threshold(d, ev.code)
                        if abs(ev.value - center) > th:
                            found = (i, {"type": "abs", "code": ev.code,
                                         "dir": 1 if ev.value > center else -1,
                                         "center": center, "thresh": th})
                    if found:
                        break
                if found:
                    break
        i, spec = found
        cfg["port"] = i
        cfg[ctl] = spec
        name = e.BTN.get(spec["code"]) if spec["type"] == "key" else e.ABS.get(spec["code"])
        if isinstance(name, list):
            name = name[0]
        extra = f" {'+' if spec.get('dir', 0) > 0 else '-'}" if spec["type"] == "abs" else ""
        print(f"got {name}{extra}")
        time.sleep(0.25)
        drain()

    for d in ports:
        d.ungrab()
    data = {"input": cfg, "output": DEFAULT_OUTPUT}
    if os.path.exists(CONFIG_PATH):
        try:
            data["output"] = json.load(open(CONFIG_PATH)).get("output", DEFAULT_OUTPUT)
        except (OSError, ValueError):
            pass
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w") as f:
        json.dump(data, f, indent=2)
    print(f"\nSaved to {CONFIG_PATH}. Now run: {sys.argv[0]}")


# ---------------------------------------------------------------- run

class Remapper:
    def __init__(self, inp, out, tap, debug):
        self.inp, self.tap, self.debug = inp, tap, debug
        self.keys = {k: e.ecodes[v] for k, v in out.items()}
        self.kbd = evdev.UInput({e.EV_KEY: sorted(set(self.keys.values()))},
                                name="gh2festival virtual keyboard")
        self.abs_state = {}
        self.held = {c: False for c in CONTROLS}   # physical state
        self.out_down = {k: False for k in self.keys}  # virtual key state
        self.pending = {}     # lane -> time to press (re-strum)
        self.last_strum = 0.0

    def is_pressed(self, ctl, key_state):
        spec = self.inp[ctl]
        if spec["type"] == "key":
            return key_state.get(spec["code"], False)
        v = self.abs_state.get(spec["code"], spec["center"])
        return (v - spec["center"]) * spec["dir"] > spec["thresh"]

    def emit(self, name, down):
        if self.out_down.get(name) == down:
            return
        self.out_down[name] = down
        self.kbd.write(e.EV_KEY, self.keys[name], 1 if down else 0)
        self.kbd.syn()
        if self.debug:
            print(f"  -> {name} {'down' if down else 'up'}")

    def strum(self, now):
        self.last_strum = now
        for lane in LANES:
            if self.held[lane]:
                if self.out_down[lane]:      # re-hit a held note
                    self.emit(lane, False)
                    self.pending[lane] = now + RESTRUM_GAP
                else:
                    self.emit(lane, True)
            else:
                self.pending.pop(lane, None)
                self.emit(lane, False)

    def update(self, key_state, now):
        new = {c: self.is_pressed(c, key_state) for c in CONTROLS}
        strummed = False
        for c in CONTROLS:
            if new[c] == self.held[c]:
                continue
            self.held[c] = new[c]
            if c in ("strum_up", "strum_down"):
                strummed |= new[c]
            elif c in LANES:
                if not new[c]:
                    self.pending.pop(c, None)
                    self.emit(c, False)
                elif self.tap or now - self.last_strum < EARLY_STRUM:
                    self.emit(c, True)
            else:  # start / starpower pass straight through
                self.emit(c, new[c])
        if strummed:
            self.strum(now)

    def flush_pending(self, now):
        for lane, t in list(self.pending.items()):
            if now >= t:
                del self.pending[lane]
                if self.held[lane]:
                    self.emit(lane, True)

    def close(self):
        for k in list(self.out_down):
            self.emit(k, False)
        self.kbd.close()


def run(args):
    if not os.path.exists(CONFIG_PATH):
        print(f"No calibration found ({CONFIG_PATH}); using default PS2 GH mapping.\n"
              f"If notes don't line up, run: {sys.argv[0]} --calibrate\n")
        cfg = {"input": DEFAULT_INPUT, "output": DEFAULT_OUTPUT}
    else:
        cfg = json.load(open(CONFIG_PATH))
    inp, out = cfg["input"], {**DEFAULT_OUTPUT, **cfg.get("output", {})}

    while True:
        ports = find_ports()
        if not ports:
            print("Waiting for the PS2 adapter...")
            time.sleep(2)
            continue
        if inp.get("port") is not None and inp["port"] < len(ports):
            devs = [ports[inp["port"]]]
        else:
            devs = ports
        for d in devs:
            d.grab()
        rm = Remapper(inp, out, args.tap, args.debug)
        for d in devs:
            for c, info in d.capabilities(absinfo=True).get(e.EV_ABS, []):
                rm.abs_state[c] = info.value
        key_state = {}
        fds = {d.fd: d for d in devs}
        print(f"Running on {', '.join(d.path for d in devs)}  "
              f"(lanes {' '.join(out[l][4:] for l in LANES)}, "
              f"overdrive {out['starpower'][4:]}, start {out['start'][4:]}). Ctrl+C to quit.")
        try:
            while True:
                timeout = None
                if rm.pending:
                    timeout = max(0, min(rm.pending.values()) - time.monotonic())
                r, _, _ = select.select(list(fds), [], [], timeout)
                for fd in r:
                    for ev in fds[fd].read():
                        if ev.type == e.EV_KEY:
                            key_state[ev.code] = ev.value != 0
                        elif ev.type == e.EV_ABS:
                            rm.abs_state[ev.code] = ev.value
                        elif ev.type == e.EV_SYN:
                            rm.update(key_state, time.monotonic())
                            continue
                        else:
                            continue
                        if args.debug:
                            print(f"{fds[fd].path} {evdev.categorize(ev)}")
                rm.flush_pending(time.monotonic())
        except OSError:
            print("Adapter disconnected, waiting for it to come back...")
            rm.close()
            time.sleep(1)
        except KeyboardInterrupt:
            rm.close()
            for d in devs:
                try:
                    d.ungrab()
                except OSError:
                    pass
            return


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--calibrate", action="store_true", help="map the guitar's buttons")
    ap.add_argument("--tap", action="store_true", help="frets hit notes without strumming")
    ap.add_argument("--debug", action="store_true", help="print raw and output events")
    args = ap.parse_args()
    calibrate(args) if args.calibrate else run(args)


if __name__ == "__main__":
    main()
