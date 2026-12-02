"""Replay presenter crop rules on the delivered MP4 and its output-frame layout."""
import argparse
from fractions import Fraction
import json
import subprocess
from time import monotonic
from pathlib import Path

from engine import media
from .autocheck_rules import issue, presenter_crop_checks


def grader_hashes():
    root = Path(__file__).parent
    paths = [Path(__file__), root / "presenter_margin_check.py", root / "presenter_check.py",
             root.parent / "navy_assets/face-qc/yunet.onnx"]
    return [media.sha(path) for path in paths]


def windows(layout, stream):
    frames = int(stream["nb_frames"])
    fps = Fraction(stream["avg_frame_rate"])
    rows = layout["windows"]
    if not isinstance(rows, list) or not rows or fps <= 0:
        raise ValueError("Expected a positive frame rate and an ordered list of windows")
    cursor = 0
    visible = False
    for row in rows:
        a, b = row["start"], row["end"]
        if type(a) is not int or type(b) is not int or a != cursor or not a < b <= frames:
            raise ValueError(f"Incomplete or overlapping layout at output frame {cursor}")
        cursor = b
        if row["role"] == "cutaway":
            continue
        if row["role"] not in {"intro", "body", "avatar", "cta"}:
            raise ValueError("Unknown presenter layout role")
        rect = row["rect"]
        if len(rect) != 4 or not all(type(x) is int for x in rect):
            raise ValueError("Expected integer panel bounds x, y, width, height")
        x, y, w, h = rect
        if min(x,y) < 0 or min(w,h) <= 0 or x+w > stream["width"] or y+h > stream["height"]:
            raise ValueError("Presenter panel falls outside the encoded frame")
        visible = True
    if cursor != frames or not visible:
        raise ValueError("Layout must cover the entire MP4 and include a presenter panel")
    return fps, rows


def inspect(movie, layout):
    started = monotonic()
    digest = media.sha(movie)
    findings = []
    coverage = []
    try:
        if layout["sha256"] != digest:
            raise ValueError("Layout belongs to a different MP4")
        fps, rows = windows(layout, media.stream(movie, "video"))
        from .presenter_margin_check import check_panel
        for row in rows:
            if row["role"] == "cutaway":
                continue
            result = check_panel(movie, row["start"], row["end"], row["rect"], step=5, horizontal=True)
            coverage.append({**row, **result})
            findings.extend(presenter_crop_checks(row["role"], fps, result))
    except Exception as exc:
        findings.append(issue("THC AutoEdit", "presenter.evidence", "presenter-layout.json",
                              str(exc), "Restore the matched layout and evaluator, then rerun.", "Complete frame coverage"))
    return {"elapsed_seconds":round(monotonic()-started,3), "sha256":digest, "status":"REWORK" if findings else "PASS", "windows":coverage, "findings":findings}


def campaign_findings(folder, spec):
    path = Path(folder) / "presenter-layout.json"
    media_path = Path(folder) / "video.mp4"
    archived = media_path.with_suffix(".qualification") / path.name
    if not path.exists() and archived.is_file():
        path = archived
    profile = str(spec.get("reference_profile", ""))
    required = bool(spec.get("presenter_layout_required")) or "v11" in profile.lower()
    expected = spec.get("presenter_layout_sha256")
    if spec.get("recipe") == "thc-existing-master" and not path.exists() and not required:
        try:
            data = subprocess.check_output(["ffprobe","-v","error","-show_entries","format_tags=comment","-of","json",str(media_path)], timeout=30)
            note = json.loads(data).get("format",{}).get("tags",{}).get("comment","")
            required = note.startswith("THC reference-review ") and "v11" in note.lower()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return [issue("THC AutoEdit","presenter.evidence",media_path.name,str(exc),
                          "Inspect the master metadata and retry.","Readable master metadata")]
    if not expected and not required and not path.exists():
        return []
    try:
        if expected and media.sha(path) != expected:
            raise ValueError("Layout changed after campaign intake")
        layout = json.loads(path.read_text(encoding="utf-8-sig"))
        return inspect(media_path, layout)["findings"]
    except (OSError, ValueError) as exc:
        return [issue("THC AutoEdit","presenter.evidence",path.name,str(exc),
                      "Supply the layout for the current export.","Readable layout bound to the MP4 SHA-256")]


def run(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("layout", type=Path)
    args = parser.parse_args(argv)
    result = inspect(args.movie, json.loads(args.layout.read_text(encoding="utf-8-sig")))
    print(json.dumps(result, ensure_ascii=False))
    return int(result["status"] != "PASS")

