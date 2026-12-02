"""Generate a reusable, sample-anchored THC cue with an isolated Earshot CLI."""
import argparse
import array
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import wave

from . import media


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def library():
    override = os.environ.get("CUTROOM_EARSHOT_LIBRARY")
    return Path(override).resolve() if override else codex_home() / "tools" / "earshot" / "sounds"


def command():
    configured = os.environ.get("CUTROOM_EARSHOT_PYTHON")
    venv = codex_home() / "tools" / "earshot" / "venv"
    python = Path(configured) if configured else venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if python.is_file():
        return [str(python.resolve()), "-I", "-X", "utf8", "-m", "earshot"]
    if not configured and (exe := shutil.which("earshot")):
        return [exe]
    raise ValueError("Install Leonxlnx/earshot from GitHub and set CUTROOM_EARSHOT_PYTHON to its Python executable.")


def inspect_wav(path):
    with wave.open(str(path), "rb") as reader:
        if (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) != (48000, 1, 2):
            raise ValueError("Expected a 48 kHz mono PCM16 cue.")
        samples = array.array("h")
        samples.frombytes(reader.readframes(reader.getnframes()))
    if sys.byteorder == "big":
        samples.byteswap()
    if not samples:
        raise ValueError("Earshot generated an empty cue.")
    marker = max(range(len(samples)), key=lambda i: abs(samples[i]))
    if samples[marker] == 0:
        raise ValueError("Earshot generated a silent cue.")
    return dict(samples=len(samples), marker_sample=marker, sample_rate=48000)


def resolve_asset(sound_id):
    if not re.fullmatch(r"earshot-[0-9a-f]{64}", sound_id):
        raise ValueError("Invalid Earshot cue ID.")
    path = library() / (sound_id + ".wav")
    if not path.is_file():
        raise ValueError(f"Missing Earshot cue: {path}")
    if media.sha(path) != sound_id.removeprefix("earshot-"):
        raise ValueError(f"Earshot cue has changed: {path}")
    return path, inspect_wav(path)


def create_cue(design, seed):
    root = library()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".cue-", dir=root) as scratch:
        raw = Path(scratch) / "take.wav"
        pcm = Path(scratch) / "cue.wav"
        args = [*command(), "make", "--sound", design, "--seed", str(seed), "--mono", "-o", str(raw), "--json"]
        made = subprocess.run(args, capture_output=True, encoding="utf-8", **media.launch_options())
        if made.returncode:
            raise ValueError(made.stderr.strip() or made.stdout.strip() or "Earshot failed to render.")
        result = json.loads(made.stdout)
        if result.get("sound") != design or not raw.is_file():
            raise ValueError("Earshot did not return the requested design.")
        media.ff("-i", raw, "-map", "0:a:0", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", pcm)
        info = inspect_wav(pcm)
        sound_id = "earshot-" + media.sha(pcm)
        target = root / (sound_id + ".wav")
        if target.is_file():
            if media.sha(target) != sound_id.removeprefix("earshot-"):
                raise ValueError(f"Existing Earshot cue has changed: {target}")
        else:
            os.replace(pcm, target)
    return dict(design=design, seed=seed, path=str(target), id=sound_id, **info)


def run(argv):
    try:
        if argv[:1] == ["cue"]:
            parser = argparse.ArgumentParser(prog="thc earshot cue", description="Generate a reusable THC sound from an exact Earshot design.")
            parser.add_argument("design", help="Design ID, for example click/soft")
            parser.add_argument("--seed", type=int, default=0)
            args = parser.parse_args(argv[1:])
            print(json.dumps(create_cue(args.design, args.seed), ensure_ascii=False, indent=2))
            return 0
        if not argv or argv == ["--help"] or argv == ["-h"]:
            print("THC: earshot cue DESIGN [--seed N] registers a sound for a timeline event. Other commands below come from Earshot.", flush=True)
            argv = ["--help"]
        return subprocess.run([*command(), *argv], **media.launch_options()).returncode
    except (OSError, ValueError, wave.Error) as error:
        print(f"THC Earshot: {error}", file=sys.stderr)
        return 1

