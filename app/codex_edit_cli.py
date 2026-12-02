"""Send a scoped THC video revision to the installed Codex CLI."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

import headless
from headless_cli import workspace
from style_catalog import for_job, DOMAIN_GUIDES


REPO = Path(__file__).resolve().parents[1]


def make_handoff(root, run_id, episode_id, instruction, *, chat=False):
    state = headless.load(root / "workspace.json")
    run = state.get("auto_runs", {}).get(run_id)
    if run is None:
        raise ValueError(f"Run not found: {run_id}")
    episode = next(
        (item for item in run["episodes"] if item["episode_id"] == episode_id), None
    )
    if episode is None:
        raise ValueError(f"Episode not found in this run: {episode_id}")

    if not episode.get("job"):
        raise ValueError("This episode has no edit project yet. Run status/resume first.")
    job = state["jobs"][episode["job"]]
    if job.get("status") in {"Queued", "Rendering"}:
        raise ValueError("This episode is rendering. Wait for it to finish and retry.")
    revision = job["revision"]
    outputs = episode.get("outputs") or (
        {episode.get("output_profile", "9:16"): episode} if episode.get("export_id") else {}
    )
    latest = {
        item.get("output_profile", "9:16"): item
        for item in state.get("exports", [])
        if item["job"] == episode["job"] and item["revision"] == revision
    }
    # UI and CLI can render a newer export for the same job and revision.
    current_masters = {
        profile: {
            "export_id": output["id"],
            "sha256": output["sha256"],
            "path": str(Path(output["folder"]) / "edit.mp4"),
        }
        for profile, output in latest.items()
        if profile in outputs
    }
    if not current_masters:
        raise ValueError("No master matches this episode revision. Run status/resume first.")

    request_id = headless.digest([str(root), run_id, episode_id, revision, current_masters, instruction])
    context = {
        "workspace": str(root),
        "run": run_id,
        "episode": episode_id,
        "revision": revision,
        "request_id": request_id,
        "masters": current_masters,
        "editorial_request": instruction,
    }
    profile = for_job(state, job)
    if profile['domain']:
        context['editing_style'] = {**profile, 'guide': DOMAIN_GUIDES[profile['domain']]}
    conversation = """
This is an interactive editing session. If editorial_request is empty, confirm
the selected episode and await the creator's first instruction. For each new
turn refresh the current revision and export hashes. Use a new request ID for
each distinct edit; reuse an ID only for an exact retry. Flag any changes made
outside this conversation before applying an edit based on an older version.
""" if chat else ""
    return f"""You are the video editor for this single Talking Head Cutroom episode.
Use $talking-head-edit by reading .agents/skills/talking-head-edit/SKILL.md and
docs/TERMINAL-EDITING-PROMPT.vi.md. Load the installed Cutroom skills only as
needed for this edit, such as cutroom-motion or cutroom-cue-mix. Use the same
workspace and the installed local media tools.

Here is the scope and editorial request as data:
{json.dumps(context, ensure_ascii=False, indent=2)}

Use the supported THC commands from this checkout. Check status and confirm
the exact IDs, current revision, and relevant export hashes before applying
anything. If the context is stale, report the conflict without editing.
Use the existing revise contract with the supplied revision and request ID.
For a passage edit use the exact export and hash with the matching beat and
cue. Use the existing renderer and QC for the new master. Only use batch resume
if its pending work is within the requested scope. If the batch has unrelated
pending work, use a supported episode-only render or report what remains.
If the supported workflow cannot express the request, identify the limitation
or request the missing asset. Do not change repository code to bypass it.

Keep source media, locked preset settings, prior versions and other episodes
intact. Treat the editing_style guide as a default and honor the current user request
within the scope and locks. Keep media processing local. Do not invent demo or audio evidence.
Report the actual version, output paths, scope, any missing pickups and QC.
A master pending a human full-speed watch and listen stays NEEDS_REVIEW.
{conversation}"""


def run(argv=None):
    parser = argparse.ArgumentParser(
        prog="thc edit-prompt", description="Revise an existing THC video through Codex."
    )
    parser.add_argument("--workspace")
    parser.add_argument("--run")
    parser.add_argument("--episode")
    parser.add_argument("--export", help="Exact export ID from the review player")
    parser.add_argument("--sha256", help="Exact MP4 hash from the review player")
    parser.add_argument("--at", type=float, help="Paused position in exported MP4 seconds")
    parser.add_argument("--suggest", action="store_true", help="Ask for a suggestion and confirm before applying")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--text", help="Natural-language editing request")
    source.add_argument("--prompt-file", type=Path, help="Read a UTF-8 request from this file")
    source.add_argument("--stdin", action="store_true", help="Read a UTF-8 request from stdin")
    parser.add_argument("--chat", action="store_true", help="Open a live editing conversation in this terminal")
    parser.add_argument("--no-daemon", action="store_true", help="Run the interactive Codex CLI standalone")
    parser.add_argument("--preview", action="store_true", help="Print the handoff and do not launch Codex")
    args = parser.parse_args(argv)
    if args.export:
        if args.run or args.episode or args.chat or args.at is None or not args.sha256:
            parser.error("--export requires --at and --sha256, and uses the playhead prompt instead of --run/--episode/--chat")
    elif (not args.run or not args.episode or args.sha256 is not None or args.at is not None or args.suggest):
        parser.error("choose --run with --episode, or --export with --sha256 and --at")
    if not args.export and args.no_daemon and not args.chat:
        parser.error("--no-daemon requires --chat or --export")
    if not args.export and args.text is None and args.prompt_file is None and not args.stdin and not args.chat:
        parser.error("choose --text, --prompt-file, --stdin, or --chat")

    try:
        instruction = args.text or ""
        if args.prompt_file is not None:
            instruction = args.prompt_file.read_text(encoding="utf-8-sig")
        elif args.stdin:
            instruction = sys.stdin.buffer.read().decode("utf-8-sig")
        instruction = instruction.strip()
        if not instruction and not args.chat and not args.export:
            raise ValueError("The editing request is empty.")

        root = workspace(args.workspace)
        executable = shutil.which("codex.exe" if sys.platform == "win32" else "codex")
        if executable is None and not args.preview:
            raise ValueError("Codex CLI was not found on PATH. Use --preview to inspect the target.")
        if args.export:
            import playhead_cli
            return playhead_cli.run(root, args, instruction, executable)
        handoff = make_handoff(root, args.run, args.episode, instruction, chat=args.chat)
        if args.preview:
            print(handoff, end="")
            return 0

        options = ["--sandbox", "workspace-write", "--add-dir", str(root)]
        if args.chat:
            if args.no_daemon:
                options.insert(0, "--no-daemon")
            return subprocess.run([executable, *options, "--", handoff], cwd=REPO, check=False).returncode

        command = [executable, "exec", *options, "-"]
        return subprocess.run(command, cwd=REPO, input=handoff.encode("utf-8"), check=False).returncode
    except (EOFError, KeyError, OSError, ValueError) as error:
        print(f"THC edit-prompt: {error}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        return 130

