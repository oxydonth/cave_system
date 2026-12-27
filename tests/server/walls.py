"""How the process that copies and checks a home's databases is shut in, seen from inside it: run
as root on the server, with the checkout's ``ops`` as its argument (tests/server/04-backup.sh).

    sudo python3 -B - /opt/cave/ops < walls.py

It starts the child as ``cave backup`` does (``ops/cave_ops/commands/_databases.py``, ``_child``),
with one change to its text: its check of a database says who and where it is instead. Then, with
a child that is not done in time, that this says nothing about the database."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, sys.argv[1])

from cave_ops.commands import _databases
from cave_ops.runner import SubprocessRunner

LOOK = """
import json, socket, time
STATUS = open("/proc/self/status")  # opened outside, read inside
def check():
    status = dict(line.split(":", 1) for line in STATUS.read().splitlines())
    seen = {name: status[name].split() for name in ("Uid", "Gid", "Groups", "NoNewPrivs")}
    seen["capabilities"] = sorted(
        {int(status[f"Cap{of}"], 16) for of in ("Inh", "Prm", "Eff", "Amb")}
    )
    seen["root"] = sorted(os.listdir("/"))
    seen["network"] = [name for _, name in socket.if_nameindex()]
    seen["parent"] = os.getppid()  # 1: the first process of its own process namespace
    return json.dumps(seen, separators=(",", ":"))
"""
SLOW = """
import time
def check():
    time.sleep(60)
"""


def ask(work: Path, change: str) -> str:
    text = _databases.CHILD.read_text(encoding="utf-8")
    before, main, after = text.rpartition("\nmain(")
    child = work / "child.py"
    child.write_text(f"{before}\n{change}{main}{after}", encoding="utf-8")
    whole, _databases.CHILD = _databases.CHILD, child
    try:
        with _databases._cell(work) as cell:
            (cell / "db").write_bytes(b"")
            return _databases._child(SubprocessRunner(), cell, "check")
    finally:
        _databases.CHILD = whole


with tempfile.TemporaryDirectory() as directory:
    seen = json.loads(ask(Path(directory), LOOK))
    _databases.TIMEOUT = 2.0
    try:
        late = ask(Path(directory), SLOW)
    except _databases.NotCopied as error:
        late = str(error)
for name, value in {**seen, "out of time:": late}.items():
    words = value if isinstance(value, list) else [value]
    sys.stdout.write(" ".join(map(str, (name, *words))) + "\n")
