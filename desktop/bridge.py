# SPDX-License-Identifier: GPL-2.0-only
"""Private child pipes. No shell, local server, credentials or radio on startup."""
import json
import queue
import subprocess
import threading
from pathlib import Path

from gi.repository import GLib

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "dist" / "nekodrop-linux"


def has_ax201_trial():
    device = Path("/sys/class/net/wlo1/device")
    try:
        return (all((ENGINE.parent / name).is_file() for name in ("nekodrop-ax201", "owly-ax201"))
                and (device / "vendor").read_text().strip() == "0x8086"
                and (device / "device").read_text().strip() == "0x06f0"
                and (device / "subsystem_device").read_text().strip() == "0x0074")
    except OSError:
        return False


class Session:
    def __init__(self, callback, discover, trial=False, concurrent=False):
        self.concurrent = concurrent
        self.trial = trial
        self.pending = queue.Queue()
        self.process = self.launch()
        self.callback = callback
        if trial or concurrent:
            self.send("start", pauseWifi=False, concurrentOnly=True, discover=discover)
        else:
            self.send("start", pauseWifi=True, discover=discover)
        threading.Thread(target=self.write, daemon=True).start()
        threading.Thread(target=self.read, daemon=True).start()

    def launch(self):
        engine = ENGINE.with_name("nekodrop-ax201") if self.trial else ENGINE
        flag = "--ax201-trial" if self.trial else "--allow-wifi-pause"
        cmd = [engine, "desktop", flag]
        if self.concurrent:
            cmd = ["/usr/bin/python3", "-Es", HERE.parent / "scripts/ax201-trial.py", "--desktop"]
        return subprocess.Popen(cmd,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, start_new_session=True)

    def send(self, action, **data):
        self.pending.put(json.dumps({"do": action, **data}).encode() + b"\n")

    def write(self):
        try:
            with self.process.stdin as pipe:
                while (line := self.pending.get()) is not None:
                    pipe.write(line)
                    pipe.flush()
        except OSError:
            pass  # The reader reports child exit on the GTK main loop.

    def read(self):
        try:
            with self.process.stdout as pipe:
                for line in pipe:
                    if not line.startswith(b"{"):
                        continue
                    event = json.loads(line)
                    GLib.idle_add(self.callback, event)
        except (OSError, ValueError):
            self.process.terminate()
        finally:
            result = self.process.wait()
            self.pending.put(None)
            GLib.idle_add(self.callback, {"event": "exit", "status": result})
