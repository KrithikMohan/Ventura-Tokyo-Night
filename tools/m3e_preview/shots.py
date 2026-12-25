#!/usr/bin/env python3
"""Isolated capture, idle RSS/CPU, and enable/disable cycle driver for nested.sh."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

BUS_NAME = "io.github.maximeallanic.M3eShots"
OBJ_PATH = "/io/github/maximeallanic/M3eShots"


def call(method, *args):
    cmd = [
        "gdbus", "call", "--session", "--dest", BUS_NAME,
        "--object-path", OBJ_PATH, "--method", f"{BUS_NAME}.{method}", *args,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"{method}({args}) failed: {res.stderr.strip() or res.stdout.strip()}")
    return res.stdout.strip()


def capture(out_dir, name):
    dest = str(Path(out_dir) / f"{name}.png")
    call("Capture", dest)
    print(f"captured {dest}", flush=True)


def find_nested_shell_pid():
    # Find the gnome-shell process inside THIS private session (matching our WAYLAND_DISPLAY).
    wd = os.environ.get("WAYLAND_DISPLAY", "")
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().decode("utf-8", errors="ignore")
        except Exception:
            continue
        if "gnome-shell" in cmdline and wd and wd in cmdline:
            return int(entry.name)
    return None


def proc_stats(pid):
    stat = Path(f"/proc/{pid}/stat").read_text().split()
    utime, stime = int(stat[13]), int(stat[14])
    clk = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
    cpu_s = (utime + stime) / clk
    rss_kb = 0
    for ln in Path(f"/proc/{pid}/status").read_text().splitlines():
        if ln.startswith("VmRSS:"):
            rss_kb = int(ln.split()[1])
            break
    return cpu_s, rss_kb


def measure_idle(pid, seconds=5.0):
    t0 = time.monotonic()
    c0, r0 = proc_stats(pid)
    time.sleep(seconds)
    t1 = time.monotonic()
    c1, r1 = proc_stats(pid)
    wall = t1 - t0
    cpu_pct = 100.0 * (c1 - c0) / wall if wall > 0 else 0.0
    return {
        "pid": pid,
        "wall_s": round(wall, 2),
        "idle_cpu_pct": round(cpu_pct, 2),
        "rss_mb_start": round(r0 / 1024.0, 1),
        "rss_mb_end": round(r1 / 1024.0, 1),
    }


def ext_cmd(action, uuid):
    return subprocess.run(["gnome-extensions", action, uuid], capture_output=True, text=True)


def ext_state(uuid):
    r = subprocess.run(["gnome-extensions", "info", uuid], capture_output=True, text=True)
    info = {}
    for ln in r.stdout.splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            info[k.strip()] = v.strip()
    return {"rc": r.returncode, "enabled": info.get("Enabled", "?"), "state": info.get("State", "?")}


def main():
    out_dir, scenario = sys.argv[1], sys.argv[2]
    out = Path(out_dir)
    time.sleep(1.5)
    call("Action", "clear-notifications", "")
    call("Action", "close", "")
    time.sleep(1.0)

    if scenario == "cycle":
        # Verify repeated enable/disable cycles + live restoration without restarting GNOME Shell.
        uuids = [
            "status-bar@maximeallanic.github.io",
            "m3e-motion@maximeallanic.github.io",
            "m3e-extensions@maximeallanic.github.io",
        ]
        pid = find_nested_shell_pid()
        results = {"initial_pid": pid, "startup_states": {u: ext_state(u) for u in uuids}, "cycles": []}

        # Capture full enabled state first
        capture(out_dir, "cycle-enabled-desktop")
        call("Action", "quick-settings", "")
        time.sleep(0.8)
        capture(out_dir, "cycle-enabled-qs")
        call("Action", "close", "")
        time.sleep(0.4)

        for n in range(1, 4):
            cyc = {"cycle": n, "disable": {}, "enable": {}}
            for u in uuids:
                r = ext_cmd("disable", u)
                time.sleep(0.35)
                cyc["disable"][u] = {"rc": r.returncode, "err": r.stderr.strip(), **ext_state(u)}
            if n == 1:
                # Capture after first disable to verify native restoration without restart!
                capture(out_dir, "cycle-disabled-desktop")
                call("Action", "quick-settings", "")
                time.sleep(0.8)
                capture(out_dir, "cycle-disabled-qs")
                call("Action", "close", "")
                time.sleep(0.4)
            for u in uuids:
                r = ext_cmd("enable", u)
                time.sleep(0.35)
                cyc["enable"][u] = {"rc": r.returncode, "err": r.stderr.strip(), **ext_state(u)}
            cyc["ping"] = call("Ping")
            cyc["same_pid"] = (find_nested_shell_pid() == pid)
            results["cycles"].append(cyc)

        # Final enabled capture after 3 full cycles
        capture(out_dir, "cycle-after3-desktop")
        call("Action", "quick-settings", "")
        time.sleep(0.8)
        capture(out_dir, "cycle-after3-qs")
        call("Action", "close", "")
        (out / "cycle-results.json").write_text(json.dumps(results, indent=2))
        print("cycle test complete", flush=True)
        return

    # Standard capture + idle CPU/RSS measurement
    pid = find_nested_shell_pid()
    # Settle briefly, then sample 5s calm idle BEFORE opening panels
    time.sleep(2.0)
    idle = measure_idle(pid, 5.0) if pid else {"error": "pid not found"}

    # Capture Desktop, Quick Settings, Calendar+Notifications
    capture(out_dir, "01-desktop")
    call("Action", "quick-settings", "")
    time.sleep(0.8)
    capture(out_dir, "02-quick-settings")
    call("Action", "close", "")
    time.sleep(0.4)

    for title, body in [
        ("System Update", "GNOME Shell 51.2 is up to date"),
        ("Ventura Tokyo Night", "M3E isolated comparison"),
    ]:
        subprocess.run(["notify-send", title, body], check=False)
    time.sleep(0.5)
    call("Action", "calendar", "")
    time.sleep(0.8)
    capture(out_dir, "03-calendar-notifications")
    call("Action", "close", "")
    time.sleep(0.3)

    t0 = time.monotonic()
    pong = call("Ping")
    ping_ms = round((time.monotonic() - t0) * 1000, 2)
    (out / "metrics.json").write_text(json.dumps({
        "scenario": scenario,
        "idle": idle,
        "ping": pong,
        "ping_ms": ping_ms,
    }, indent=2))
    print(f"done {scenario} idle={idle} ping_ms={ping_ms}", flush=True)


if __name__ == "__main__":
    main()
