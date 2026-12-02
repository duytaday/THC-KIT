# Talking Head Cutroom

Claude Code users can start with the [project workflow and commands](CLAUDE.md).

A local Codex workflow for English or Vietnamese presenter videos. Use a separate checkout for each client's work. Keep original media, briefs and revision folders on that client's machine.

The [source-bound demo focus CLI](docs/DEMO-FOCUS-RECIPE.md) adds readable control
zooms, actual result holds and independent rendered-pixel checks. Its reusable
[recipe templates](examples/demo-focus/) require current-episode source and
landmark rebinding. Exports still need their own master and listening review.

The optional [Motion library integration](docs/MOTION-LIBRARY-INTEGRATION-2026-11-15.vi.md) includes the pinned [Motion AI skill](.agents/skills/motion/SKILL.md) and [v040 editing handoff](docs/EDIT-V040-WITH-MOTION-LIBRARY.vi.md). Its public MCP configuration is in `.codex/config.toml`; hosted tools are optional, and paid capabilities require a separate account. Local rendering continues through the existing pinned runtime.

## Start

For your first edit, open **Hướng dẫn dựng video đầu tiên** in Project, Library or Outputs. The guide supplies a Codex request with your current workspace and preset version. Replace the example recording, script and source folder, then send the request in Codex. Review the resulting MP4 in Outputs.

For developing the kit, use the [full THC-KIT master prompt](docs/THC-KIT-MASTER-PROMPT.vi.md). It preserves all twelve requirement sections and separates the verified source checkpoint from remaining implementation and real-media acceptance.

For a whole folder with the UI closed, use the [headless batch CLI](docs/HEADLESS-AUTO-EDIT.vi.md) and [terminal editing prompt](docs/TERMINAL-EDITING-PROMPT.vi.md). Project, Library and Outputs share the same workspace, including A/B/C, pickups and version history.

Cutroom now includes a local batch UI, script-driven intro/demo artifacts and a
separate reference-training intake. See [the app guide](app/README.md) and
[actual implementation results](docs/CUTROOM-RESULTS.vi.md). Start it with
`python app/app.py --data .\output\cutroom-workspace` from this D checkout (Python3.11+).
The built-in path requires no model checkpoint or paid agent credentials.

Use the [THC hill climbing skill](.agents/skills/thc-hill-climb/SKILL.md) to
compare one change on matched development cases. The [sprint harness guide](docs/SPRINT-HARNESS.vi.md)
covers batch resume, missing demo footage and revision-bound posting packs.

The [multi-turn editing workflow](docs/EDITING-EVALS.vi.md) adds persisted public
requests/tool history, retry-safe feedback, selected style locks, export-clock
hook review and explicit master-bound approval. See the
[v005 model/render results](docs/MOTION-PLANNER-V005.vi.md): the adapter was really
trained and loaded, but no quality improvement or production promotion is claimed.

Optional [pinned video skills](talking-head-qc/integrations/video-skill-set.md)
add HyperFrames HTML animations, Claude editing style adapters and a searchable
catalog. See the [local architecture decision](docs/ARCHITECTURE-RESEARCH.vi.md)
and [actual integration results](docs/VIDEO-SKILL-INTEGRATION-RESULTS.vi.md).
Installed templates and experimental model outputs still need per-episode proof
and exact-master review.

The existing [$talking-head-edit skill](.agents/skills/talking-head-edit/SKILL.md)
now covers the real-footage workflow: three evidence-backed hooks, audiovisual
shot planning, twenty component specifications, local UI rendering and exact-master
review. [Buyer acceptance results](docs/REAL-FOOTAGE-RESULTS.vi.md) distinguish
rendered variants from editorial approval. Use your own media; customer recordings
and the reference corpus are not distributed. The optional generative lab does not
replace the recorded presenter, voice or actual product demonstrations.

Final exports use the [six-gate QC hooks](talking-head-qc/FINAL-QC-HOOKS.md).
Prepare the acceptance profile before rendering, then use `qc_hook.py render`
or `after-render`. The hook retains report history and blocks release on a
confirmed defect or missing actual review. The local MoneyPrinterTurbo adapter
runs post-render QC automatically; CapCut exports enter the same hook manually.
Synthetic smoke results never approve a real customer master.

Install Python 3.10+, FFmpeg and ffprobe on PATH. Install the tested upstream editing skill with npx --yes ffmpeg-skill@3.2.3 --codex. Use a working Python environment and install a local multilingual transcription engine when the recording needs transcription. Record the actual interpreter and installed skill directory during setup.

From the repository root, replacing the skill path with your installation, run

```sh
python -m unittest discover -s talking-head-qc/tools -p "test_*.py"
python talking-head-qc/tools/smoke_test.py --skill-root "/path/to/ffmpeg-skill"
```

Copy talking-head-qc/templates/brief.md to briefs/<job>.md. Put footage in input/a-roll/ and input/b-roll/. Open the checkout in Codex and use

```text
$talking-head-edit Edit my footage from briefs/demo.md. Render output/demo/v001/, run QC, and prepare it for final human review.
$talking-head-edit Revise output/demo/v001/. At 00:18, show the actual result and hold until readable. Keep v001 and report before/after timestamps.
```

## Review and delivery

Follow talking-head-qc/SETUP-PROMPT.md for editorial acceptance tests and talking-head-qc/README.md for file formats and exit codes. The checker verifies technical properties and the association of written evidence with the revision's file hashes. A final human reviewer inspects the master, records evidence and enters their name in review.json under approved_by. The field records responsibility and does not authenticate identity.

The smoke test generates synthetic footage and simulated approval records to exercise the decision logic. A passing smoke test establishes that the toolchain works. Actual dialogue, mobile readability, proof and claims require review on each final master.

### Render storage

After saving a master that passed the full decode check, Cutroom removes its own scratch video files from that export folder. These include temporary picture-and-voice mixes and caption-repair segments. A failed export retains its troubleshooting files. Originals, saved A/B comparisons, scene previews and review evidence are kept. When cleanup finds scratch files it writes the outcome to `render-cleanup.json` next to the master.

Run `python app/cli.py storage report --workspace <path>` to measure source and export files per project. Deleting prior master versions is a separate operation that uses the measured plan and specific approved export IDs. For a published revision, use **Đã đăng · dọn bản xuất trên D** in its posting package. See [the posted storage rules and hooks](docs/POSTED-STORAGE.vi.md).

## Optional capture and motion tools

Recordly is available from https://github.com/webadderallorg/Recordly/releases. Capture both the action and its result, keep the editable project with its original recordings, and export MP4. From the repository root run

```sh
python talking-head-qc/tools/import_recordly.py "/captures/demo.mp4" --job demo --beat proof --project "/captures/demo.recordly"
```

Omit --project if the editable project is unavailable. The importer saves a fresh take under input/b-roll/<job>/ and records the media hash, beat and original paths. Saved project paths refer to local files. Back up those files with their linked recordings.

Use https://github.com/Vincentwei1021/video-shotcraft for motion inserts specified by the brief. Keep its editable composition with the job and inspect the assembled master through the same QC process. These tools are installed separately from this repository.

The optional [talking-head-editor integration](talking-head-qc/integrations/talking-head-editor.md)
adds word-timed JS graphics and a Windows HyperFrames/NVENC bridge. Its local
overrides preserve this kit's Vietnamese transcription, Recordly proof, version
history and final human QC. Use `$talking-head-edit` as the editing entry point.

[MoneyPrinterTurbo](talking-head-qc/integrations/moneyprinterturbo.md) is installed
in a separate local checkout for topic/script videos and prepared-media assembly.
Its kit adapter preserves real narration and imports outputs into versioned QC.

## Client material

Git ignores input/, output/, briefs/, references/ and Recordly projects. Check git status before sharing changes. Ignore rules protect newly added files. They do not remove material already tracked by Git. Per-machine paths, linked assets and output history need their own local backup.


Local Recordly capture plugin: [setup, tested results and limits](docs/RECORDLY-PLUGIN.vi.md).
