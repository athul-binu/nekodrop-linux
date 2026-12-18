"""Run the two implementations as separate unprivileged processes on ::1."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

def abort(*_):
    raise TimeoutError("No completion in 40 seconds")

signal.signal(signal.SIGALRM, abort)
env = {k: v for k, v in os.environ.items() if not k.startswith("NEKODROP_")}
neko, owly = sys.argv[1:]

@contextlib.contextmanager
def process(*args):
    child = subprocess.Popen(args, env=env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=5)

def send(proc, **data):
    print(json.dumps(data), file=proc.stdin, flush=True)

def wait_for(proc, event, state=None):
    for line in proc.stdout:
        item = json.loads(line)
        if item["event"] in ("lost", "fatal", "error") or item.get("state") in ("failed","refused","declined"):
            raise RuntimeError(item)
        if item["event"] == event and (state is None or state == item.get("state")):
            return item
    raise RuntimeError(f"EOF before {event}")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

with tempfile.TemporaryDirectory() as tmp:
    signal.alarm(40)
    root = Path(tmp)
    inbox = root / "neko"
    inbox.mkdir()
    other = root / "owly"
    other.mkdir()
    args = [neko, "--loopback", "--port", "0", "--name", "NekoDrop",
            "--keys", root/"keys", "--outdir", inbox, "--flags", "0x89"]
    payload = os.urandom(208981)
    with process(*args) as server:
        port = str(wait_for(server, "receiving")["port"])
        for mode in ["gzip", "dvzip"]:
            src = root / (mode+".bin")
            src.write_bytes(payload)
            with process(owly, src, port, *([mode] if mode=="dvzip" else [])) as client:
                ask = wait_for(server, "asked")
                send(server, do="answer", id=ask["id"], accept=True)
                wait_for(server, "stored")
                if client.wait(timeout=8) or digest(src)!=digest(inbox/src.name):
                    raise RuntimeError("Owly to NekoDrop failed")
                print("Owly -> NekoDrop", mode, digest(src),flush=True)
        send(server,do="quit")
        server.wait(timeout=5)
    with process(owly,other) as server:
        port=int(server.stdout.readline())
        with process(*args,"--peer",f"[::1]:{port}") as client:
            wait_for(client,"receiving")
            send(client,do="look",on=True)
            peer=wait_for(client,"peer")
            send(client,do="send",id="s1",peer=peer["targetId"],files=[str(src)])
            wait_for(client,"send","sent")
            if server.wait(timeout=8) or digest(src)!=digest(other/src.name):
                raise RuntimeError("NekoDrop to Owly failed")
            print("NekoDrop -> Owly",digest(src),flush=True)
            send(client,do="quit")
            client.wait(timeout=5)
    signal.alarm(0)
