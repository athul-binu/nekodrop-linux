#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""One local, timed concurrent-only session. No installation or saved network profiles."""
import json
import math
import os
from pathlib import Path
import queue
import re
import subprocess as sp
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "dist/owly-ax201"
DEV = Path("/sys/class/net/wlo1")
BUS = "io.github.t4t5.Owly"
NAMES = ["owlygo0", "owlymon0", "awdl0"]
NET = Path("/sys/class/net")
UNIT = "nekodrop-ax201"
events = queue.Queue()


def command(*args):
    return sp.check_output(args, text=True, timeout=5, stderr=sp.DEVNULL).strip()


def report(*args):
    print(*args, flush=True, file=sys.stderr)


def channel(name):
    if not (NET / name).exists():
        return None
    out = command("iw", "dev", name, "info")
    m = re.search(r"\bchannel (\d+) ", out)
    return int(m[1]) if m else None


def snapshot():
    # Compare identifiers only in memory. No SSID, BSSID, UUID or address in results.
    link = command("iw", "dev", "wlo1", "link")
    route = json.loads(command("ip", "-j", "route", "show", "default", "dev", "wlo1"))
    ap = re.search(r"Connected to (\S+)", link)
    if not route or not ap:
        raise RuntimeError("Wi-Fi association or gateway missing")
    return (ap[1], route[0].get("gateway"), (DEV / "carrier_changes").read_text(),
            command("nmcli", "-g", "GENERAL.CON-UUID", "device", "show", "wlo1"),
            channel("wlo1"), (DEV / "ifindex").read_text())


def check():
    if os.geteuid() == 0 or os.getenv("SSH_CONNECTION") or not os.getenv("DBUS_SESSION_BUS_ADDRESS"):
        raise SystemExit("Start this as a signed-in local desktop user.")
    for path in [HELPER, ROOT / "dist/nekodrop-ax201"]:
        if not path.is_file() or path.is_symlink() or path.stat().st_mode & 0o022:
            raise SystemExit("Build the two private test binaries first. No group or public writes.")
    if any((NET / n).exists() for n in NAMES):
        raise SystemExit("A temporary interface is already in use.")
    if (DEV / "device/device").read_text().strip() != "0x06f0":
        raise SystemExit("This helper is for the AX201 06f0 only.")
    if (DEV / "device/subsystem_device").read_text().strip() != "0x0074":
        raise SystemExit("Unexpected AX201 subsystem.")
    if (Path("/run/owly/journal.json").exists() or Path("/run/nekodrop-ax201/journal.json").exists()):
        raise SystemExit("Resolve the previous radio journal before starting.")
    if sys.argv[1:] == ["--start"] and "io.github.nekodrop.Linux.AX201" in command(
            "busctl", "--user", "list", "--acquired", "--no-pager"):
        raise SystemExit("Close the previous AX201 test window first.")
    if BUS in command("busctl", "--system", "list", "--acquired", "--no-pager"):
        state = command("busctl", "--system", "--auto-start=no", "get-property",
                        BUS, "/io/github/t4t5/Owly", BUS + ".Radio1", "State")
        if state != 's "idle"':
            raise SystemExit("Owly is busy. Finish the active transfer first.")
    before = snapshot()
    if None in before or before[4] == 6 or before[3] in ("", "--"):
        raise SystemExit("No suitable connected station.")
    return before


def watch(proc, origin):
    for line in proc.stdout:
        events.put((origin, line.strip()))
    events.put((origin, "closed"))


def start(argv, origin):
    child = sp.Popen(argv, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.STDOUT,
                     text=True, errors="replace", start_new_session=True)
    threading.Thread(target=watch, args=(child, origin), daemon=True).start()
    return child


def service():
    # The packaged service is idle. systemd stops it before handing its D-Bus
    # name to this one-shot replacement. It remains D-Bus activatable afterward.
    restrictions = [
        "After=owlyd.service", "Conflicts=owlyd.service",
        "RuntimeMaxSec=700", "TimeoutStopSec=30", "RuntimeDirectory=nekodrop-ax201",
        "RuntimeDirectoryMode=0755", "RuntimeDirectoryPreserve=yes",
        "CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW",
        "AmbientCapabilities=CAP_NET_ADMIN CAP_NET_RAW",
        "NoNewPrivileges=yes", "ProtectSystem=strict", "ProtectHome=tmpfs",
        "BindReadOnlyPaths=" + str(HELPER), "PrivateTmp=yes", "ProtectKernelModules=yes",
        "ProtectKernelLogs=yes", "ProtectControlGroups=yes", "ProtectClock=yes",
        "RestrictNamespaces=yes", "RestrictRealtime=yes", "RestrictSUIDSGID=yes",
        "LockPersonality=yes", "MemoryDenyWriteExecute=yes", "SystemCallArchitectures=native",
        "SystemCallFilter=@system-service", "SystemCallErrorNumber=EPERM",
        "RestrictAddressFamilies=AF_UNIX AF_NETLINK AF_PACKET AF_INET AF_INET6",
        "DevicePolicy=closed", "DeviceAllow=/dev/net/tun rw",
    ]
    return start(["/usr/bin/systemd-run", "--system", "--collect", "--wait", "--pipe",
                  "--service-type=exec", "--unit=" + UNIT, "--description=NekoDrop AX201 Wi-Fi trial",
                  *["--property=" + p for p in restrictions], str(HELPER)], "helper")


def summary(phase, samples):
    good = sorted(n for n in samples if n is not None)
    p95 = good[math.ceil(len(good) * 0.95) - 1] if good else None
    report(phase, "gateway replies", len(good), "/", len(samples), "p95 ms", p95)


def restore():
    try:
        command("busctl", "--system", "get-property", BUS, "/io/github/t4t5/Owly",
                BUS + ".Radio1", "State")
        report("Packaged service", command("systemctl", "is-active", "owlyd"))
    except sp.SubprocessError:
        report("Packaged service state needs checking")


def desktop():
    # The GTK parent supplies the start handshake on stdin. Only the unprivileged
    # engine inherits that pipe. The systemd service never sees offers or files.
    try:
        before = check()
        helper = service()
        serving = False
        replies = 0
        seen = 0
        while True:
            _, line = events.get(timeout=120)
            if line == "closed":
                raise RuntimeError("Ubuntu did not start the AX201 helper. Check authorization and retry.")
            if "serving " + BUS in line:
                serving = True
            elif serving and line.startswith("gateway "):
                seen += 1
                replies = 0 if line == "gateway missed" else replies + 1
                if seen > 12:
                    raise RuntimeError("The router is not responding consistently. AirDrop stayed off.")
                if replies >= 3:
                    break
        if snapshot() != before:
            raise RuntimeError("The Wi-Fi connection changed before AirDrop started.")
        proc = sp.Popen([ROOT / "dist/nekodrop-ax201", "desktop", "--ax201-trial"])
        # Drain the helper output while the client owns its D-Bus lease.
        while proc.poll() is None:
            try:
                events.get(timeout=0.4)
            except queue.Empty:
                pass
        result = proc.wait()
        try:
            helper.wait(timeout=5)
        except sp.TimeoutExpired:
            # No Acquire was issued (e.g. a failed local handshake). The
            # helper has its own timeout. Never touch a different lease.
            return result or 1
        if any((NET / n).exists() for n in NAMES):
            raise RuntimeError("Check Wi-Fi. Temporary interfaces are still present.")
        restore()
        return result
    except (SystemExit, RuntimeError) as exc:
        message = str(exc)
    except (OSError, sp.SubprocessError, queue.Empty, ValueError):
        message = "The Wi-Fi test could not start. Check your connection and local authorization."
    print(json.dumps({"event": "error", "message": message}), flush=True)
    return 1


def main():
    if sys.argv[1:] == ["--desktop"]:
        return desktop()
    if sys.argv[1:] not in (["--check"], ["--start"]):
        raise SystemExit("Use --check for preflight or --start for one live AX201 trial.")
    before = check()
    report("Station connected on channel", before[4], "and Owly idle")
    if sys.argv[1] == "--check":
        return
    helper = service()
    waiting, active, attempted, stored = False, False, False, False
    samples = {"before": [], "during": []}
    changed = checks = received = 0
    last = time.monotonic()
    start_time = last
    previous = None
    while True:
        try:
            origin, line = events.get(timeout=0.25)
        except queue.Empty:
            origin, line = "", ""
        if origin == "helper":
            if line == "closed":
                break
            if "serving " + BUS in line:
                waiting = True
                report("Trial service ready. Measuring the router baseline.")
            elif line.startswith("gateway "):
                sample = line.split()[1]
                if active or not attempted:
                    samples["during" if active else "before"].append(
                        None if sample == "missed" else float(sample))
            elif "the radio didn't come up" in line or "ending the lease" in line or "concurrent mode up" in line:
                report(re.sub(r"[\da-fA-F:]{10,}", "[redacted]", line))
            elif any(s in line for s in ("Failed", "denied", "Authentication", "Error:", "not authorized", "status=")):
                report(re.sub(r"[\da-fA-F:]{10,}", "[redacted]", line[:280]))
        elif origin == "ui" and line.startswith("Trial "):
            if line == "Trial lease":
                active = True
                report("Radio acquired, station channel", channel("wlo1"), "GO channel", channel("owlygo0"))
            elif line == "Trial restoring":
                active = False
            elif line == "Trial stored":
                stored = True
            if line.startswith("Trial bytes "):
                if not received and int(line.split()[-1]) > 0:
                    report("File data arriving")
                received = int(line.split()[-1])
            else:
                report(line)
        if waiting and not attempted and len(samples["before"]) >= 12:
            attempted = True
            summary("Baseline", samples["before"])
            if None in samples["before"][-3:] or snapshot() != before:
                report("Unstable connection. No session requested.")
            else:
                report("Launching the user desktop receiver")
                start(["/usr/bin/python3", str(ROOT / "desktop/nekodrop.py"),
                       "--ax201-trial", "--start"], "ui")
        now = time.monotonic()
        if now - last >= 1 and waiting:
            last = now
            try:
                same = snapshot() == before
            except (RuntimeError, OSError, sp.SubprocessError):
                same = False
            checks += 1
            changed += int(not same)
            if same != previous:
                report("Wi-Fi matches initial connection", same)
                previous = same
            if active and checks % 20 == 0:
                report("Elapsed seconds", int(now - start_time), "changed samples", changed,
                       "last progress bytes", received)
                summary("Active", samples["during"])
    rc = helper.wait()
    time.sleep(1)
    clean = all(not (NET / name).exists() for name in NAMES)
    try:
        same = snapshot() == before
    except (RuntimeError, OSError, sp.SubprocessError):
        same = False
    summary("Active", samples["during"])
    report("Helper exit", rc, "stored", stored, "changed samples", changed, "of", checks,
           "connection unchanged", same, "interfaces cleaned", clean)
    if waiting and clean:
        # Restore normal D-Bus ownership without requesting a radio lease.
        restore()
    return int(bool(rc or not (stored and same and clean and not changed)))


if __name__ == "__main__":
    sys.exit(main())
