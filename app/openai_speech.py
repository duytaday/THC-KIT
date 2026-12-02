"""Optional OpenAI Whisper provider. The editing application imports only the stdlib here."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def configuration():
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "tools/openai-whisper"
    executable = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    return {
        "engine": "openai-whisper",
        "python": os.environ.get("CUTROOM_OPENAI_WHISPER_PYTHON") or str(home / "venv" / executable),
        "model": os.environ.get("CUTROOM_OPENAI_WHISPER_MODEL") or str(home / "models/base.pt"),
    }


def versions(config):
    from engine import media
    packages = ("openai-whisper", "torch", "numpy", "tiktoken", "numba")
    code = ("import json,importlib.metadata as m;print(json.dumps("
            "{p:m.version(p) for p in " + repr(packages) + "}))")
    result = subprocess.run([config["python"], "-I", "-c", code], capture_output=True,
                            text=True, timeout=30, **media.launch_options())
    if result.returncode:
        raise ValueError("Install openai-whisper into CUTROOM_OPENAI_WHISPER_PYTHON (see docs/OPENAI-WHISPER.vi.md)")
    return json.loads(result.stdout)


def transcribe(request):
    import torch
    import whisper

    path = Path(request["model"])
    name = path.stem
    # Registered names carry the official checksum and word-alignment head masks.
    url = whisper._MODELS.get(name)
    if not url:
        raise ValueError("Use an official named .pt checkpoint, for example base.pt")
    if name.endswith(".en") and request["language"] not in ("en", "english"):
        raise ValueError("Choose a multilingual checkpoint for this language")
    expected = url.split("/")[-2]
    if request["model_sha256"] != expected:
        raise ValueError("Local Whisper checkpoint differs from the official SHA-256")
    started = time.monotonic()
    audio = whisper.load_audio(request["source"])
    seconds = len(audio) / whisper.audio.SAMPLE_RATE
    if not seconds or not audio.any():
        raise ValueError("The recording has no audible samples")
    requested = request["device"]
    if requested not in ("auto", "cuda", "cpu"):
        raise ValueError("CUTROOM_ASR_DEVICE must be auto, cuda or cpu")
    first = ("cuda" if torch.cuda.is_available() else "cpu") if requested == "auto" else requested
    attempts = []
    for device in ([first, "cpu"] if first == "cuda" and requested == "auto" else [first]):
        try:
            # A file path keeps inference offline. Restore the upstream mask for this named model.
            model = whisper.load_model(str(path), device=device)
            model.set_alignment_heads(whisper._ALIGNMENT_HEADS[name])
            data = model.transcribe(audio, task="transcribe", language=request["language"],
                                    word_timestamps=True, verbose=None, fp16=device == "cuda",
                                    temperature=0, initial_prompt=request["prompt"])
            break
        except (RuntimeError, MemoryError) as error:
            if device != "cuda" or requested != "auto":
                raise
            attempts.append({"device": device, "error": str(error)[-350:]})
    words, segments = [], []
    for segment in data["segments"]:
        section = []
        for token in segment.get("words", []):
            text = token["word"].strip()
            start, end = token["start"], token["end"]
            if not text or not all(map(math.isfinite, (start, end))):
                continue
            start, end = max(0, start), min(seconds, end)
            if end <= start:
                continue
            section.append(dict(text=text, start=start, end=end, probability=token["probability"]))
        if section:
            words.extend(section)
            segments.append(dict(start=section[0]["start"], end=section[-1]["end"], text=segment["text"].strip()))
    if not words:
        raise ValueError("No timed speech recognized. Check the recording or supply a reviewed SRT.")
    return dict(schema_version=1, engine="openai-whisper", model=name, device=device,
                language=data["language"], language_probability=None, words=words, segments=segments,
                compute_type="float16" if device == "cuda" else "float32",
                terminology_prompt=request["prompt"], attempts=attempts,
                runtime_seconds=time.monotonic()-started, listening_review="UNVERIFIED")


def caption_text(words):
    from speech import captions

    # Whisper can time the percent sign separately from its number.
    # Keep the raw timings in JSON and the whole figure together in SRT.
    display_words = []
    for word in words:
        suffix = word["text"]
        if (display_words and display_words[-1]["text"][-1].isdigit()
                and suffix.rstrip(".,!?;:") == "%"):
            number = display_words[-1]
            display_words[-1] = dict(number, text=number["text"] + suffix, end=word["end"])
        else:
            display_words.append(word)
    return captions(display_words)


def load(root, source, source_hash, config, language, prompt):
    from engine import media

    model = Path(config["model"]).expanduser().resolve()
    if not model.is_file():
        raise ValueError("Set CUTROOM_OPENAI_WHISPER_MODEL to a local official .pt checkpoint")
    weights = media.sha(model)
    runtime = versions(config)
    worker = Path(__file__).resolve()
    device = os.environ.get("CUTROOM_ASR_DEVICE", "auto")
    worker_hash = media.sha(worker)
    key = hashlib.sha256(json.dumps([config["engine"], model.stem, weights, runtime, worker_hash,
                                     language, prompt, device]).encode()).hexdigest()[:20]
    folder = Path(root) / "transcripts" / source_hash / ("openai-" + key)
    cache = folder / "transcript.json"
    def cached():
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data["source_sha256"] != source_hash or data["model_files"] != {model.name: weights}:
            raise ValueError("Whisper cache metadata differs from this recording or checkpoint")
        return dict(data, cache_hit=True, transcript_path=str(cache), srt_path=str(folder/"captions.srt"))
    if cache.is_file():
        data = cached()
        if not (folder/"captions.srt").is_file():
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                restored = Path(temp) / "captions.srt"
                restored.write_text(data["srt"], encoding="utf-8")
                restored.replace(folder/"captions.srt")
        return data
    request = dict(source=str(source), model=str(model), model_sha256=weights,
                   language=language, prompt=prompt, device=device)
    env = os.environ.copy()
    env.setdefault("NUMBA_CACHE_DIR", str(Path(root).resolve() / "asr" / "numba-cache"))
    result = subprocess.run([config["python"], "-I", "-X", "utf8", "-B", str(worker)],
                            input=json.dumps(request), text=True, encoding="utf-8",
                            capture_output=True, timeout=900, env=env, **media.launch_options())
    if result.returncode:
        raise ValueError("OpenAI Whisper: " + result.stderr.strip()[-850:])
    data = json.loads(result.stdout)
    if media.sha(source) != source_hash:
        raise ValueError("The recording changed during transcription. Retry with the current recording.")
    data.update(source_sha256=source_hash, worker_sha256=worker_hash, runtime_versions=runtime,
                model_files={model.name: weights}, srt=caption_text(data["words"]))
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        pending = Path(temp) / "complete"
        pending.mkdir()
        media.write_json(pending / "transcript.json", data)
        (pending / "captions.srt").write_text(data["srt"], encoding="utf-8")
        try:
            pending.rename(folder)
        except OSError:
            if cache.is_file() and (folder/"captions.srt").is_file():
                return cached()
            raise
    return dict(data, cache_hit=False, transcript_path=str(cache), srt_path=str(folder/"captions.srt"))


def cli(argv):
    from headless_cli import workspace
    from speech import load_or_transcribe

    parser = argparse.ArgumentParser(prog="thc whisper", description="Transcribe a local recording to SRT and word-timed JSON.")
    parser.add_argument("recording", type=Path)
    parser.add_argument("--workspace", help="THC workspace for the transcript cache")
    parser.add_argument("--language", default="vi", help="Speech language, or auto to detect")
    parser.add_argument("--term", action="append", default=[], help="Episode-specific terminology, repeatable")
    args = parser.parse_args(argv)
    try:
        result = load_or_transcribe(workspace(args.workspace), {"path": str(args.recording.resolve(strict=True))},
                                    None if args.language == "auto" else args.language, args.term, engine="openai-whisper")
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(2, f"THC Whisper: {error}\n")
    print(json.dumps({key:result[key] for key in ("engine","model","device","language","cache_hit","transcript_path","srt_path","listening_review")},ensure_ascii=False,indent=2))
    return 0


if __name__ == "__main__":
    try:
        print(json.dumps(transcribe(json.load(sys.stdin)), ensure_ascii=False))
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
