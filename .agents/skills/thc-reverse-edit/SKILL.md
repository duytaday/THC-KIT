---
name: thc-reverse-edit
description: Analyze authorized local style references into timestamped evidence and reconstruct a reusable THC comparison style. Use for folder-to-style requests, then verify an actual edit with a different recording.
---

# Reverse editing in THC

Read [the CLI and schemas](../../../docs/reverse-edit.md). Keep reference, candidate and episode execution as separate artifacts. Inspect original PTS samples and mark uncertain cuts and audio cues. Create a conditional rule only after identifying an observed pattern and a counterexample.

Run the installed renderer with new labels, values and a reveal anchored to the new episode. Supply the rendered clip as an illustration in the existing THC manifest. If evidence for a software action and its visible result is missing, keep the presenter and use the existing pickup path. If a dependency is missing, verify the remaining evidence and retain the fallback.

For resume, use the persisted THC run ID. Confirm transfer through the final MP4, inspect frames around reveal and return, check audio measurements and preserve NEEDS_REVIEW until the user reviews the exact result.
