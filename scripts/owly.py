#!/usr/bin/env python3
"""Build a pinned helper package or test the wire protocol. Never installs anything."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "b611c3024924cf9fa20a048dfeaaafd3ce1e39c2"
REPO = "https://github.com/t4t5/owly.git"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("task", choices=["package", "interop", "ax201"])
parser.add_argument("--source", type=Path, help="existing Owly Git clone containing the pinned commit")
args = parser.parse_args()
if os.geteuid() == 0:
    raise SystemExit("Build as an ordinary user.")
build = Path(os.getenv("CARGO_TARGET_DIR", ROOT / "target")).resolve()
env = dict(os.environ, CARGO_TARGET_DIR=str(build), OUT=str(ROOT / "dist"))
env.setdefault("CARGO_BUILD_JOBS", "3")


def run(*cmd, cwd=ROOT):
    subprocess.run(cmd, check=True, cwd=cwd, env=env)


with tempfile.TemporaryDirectory(prefix="nekodrop-build-") as scratch:
    folder = Path(scratch)
    source = args.source
    if source is None:
        source = folder / "repo"
        run("git", "init", "--quiet", source)
        run("git", "-C", source, "fetch", "--depth=1", REPO, COMMIT)
    archive = folder / "source.tar"
    run("git", "-C", source, "archive", "--output", archive, COMMIT)
    tree = folder / "source"
    tree.mkdir()
    run("tar", "-xf", archive, "-C", tree)
    if args.task == "ax201":
        run("git", "apply", ROOT / "interop/ax201.patch", cwd=tree)
        run("cargo", "build", "--locked", "--release", "-p", "owlyd", "--example", "ax201", cwd=tree)
        run("python3", ROOT / "scripts/check-licenses.py")
        out = ROOT / "dist"
        out.mkdir(exist_ok=True)
        for src, name, bits in [(tree / "LICENSE", "OWLY-LICENSE", 0o644),
                                (build / "release/nekodrop-linux", "nekodrop-ax201", 0o755),
                                (build / "release/examples/ax201", "owly-ax201", 0o755)]:
            with tempfile.NamedTemporaryFile(dir=out, delete=False) as tmp:
                tmp.write(src.read_bytes())
            path = Path(tmp.name)
            path.chmod(bits)
            path.replace(out / name)
    elif args.task == "package":
        (ROOT / "dist").mkdir(exist_ok=True)
        run("./packaging/package.sh", "deb", cwd=tree)
    else:
        examples = tree / "crates/owly-airdrop/examples"
        examples.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / "interop/peer.rs", examples / "peer.rs")
        run("cargo", "build", "--locked", "-p", "nekodrop-airdrop", "--bin", "nekodrop-airdrop")
        run("cargo", "build", "--locked", "-p", "owly-airdrop", "--features", "mdns",
            "--example", "peer", cwd=tree)
        run("python3", ROOT / "interop/exchange.py", build / "debug/nekodrop-airdrop",
            build / "debug/examples/peer")
