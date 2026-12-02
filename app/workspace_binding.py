"""Bind an interactive CLI checkout to the same workspace as the open editor."""
import argparse
import json
import os
from pathlib import Path
import tempfile


def pointer(base):
    for directory in (base, *base.parents):
        path = directory/".thc-workspace.json"
        if path.is_file():
            return path
    return base/".thc-workspace.json"


def remember(root, *, explicit=False, base=None):
    root = Path(root).resolve()
    binding = pointer(Path(base or Path.cwd()).resolve())
    data = json.dumps({"workspace":str(root)},ensure_ascii=False,indent=2)
    if not explicit:
        # First binding wins. An explicit test run in a second workspace cannot redirect the user's CLI.
        try:
            with binding.open("x",encoding="utf-8") as output:
                output.write(data)
            return True
        except FileExistsError:
            return False
    if not (root/"workspace.json").is_file():
        raise ValueError("Choose an existing THC workspace containing workspace.json.")
    with tempfile.NamedTemporaryFile(dir=binding.parent,delete=False,mode="w",encoding="utf-8") as handle:
        handle.write(data)
        temp = Path(handle.name)
    try:
        os.replace(temp,binding)
    finally:
        temp.unlink(missing_ok=True)
    return True


def run(argv):
    p=argparse.ArgumentParser(prog="thc workspace")
    p.add_argument("command",choices=["show","use"])
    p.add_argument("path",type=Path,nargs="?")
    args=p.parse_args(argv)
    if args.command=="use":
        if args.path is None:
            p.error("use requires a workspace path")
        remember(args.path,explicit=True)
    file=pointer(Path.cwd())
    print(file.read_text(encoding="utf-8-sig") if file.is_file() else json.dumps({"workspace":None}))
    return 0
