---
name: cutroom-master-review
description: Inspect an exported Cutroom MP4 against the frozen brief, timeline and six QC gates, recording timecoded findings and actual review modalities.
---

Run `python app/cli.py qc VERSION-FOLDER`; inspect qc.json and cue-sheet.json.
Fully decode the exact delivered master; verify frame count, format, captions,
audio, hash and actual rerender receipt. Review opening/payoff, proof, Vietnamese
captions, motion/SFX, voice/mix and export. At phone size/1× identify the control,
action and readable result; for five promised repos require all five own demos.

Record the frames/words/cues actually checked, source and master timecodes, who
watched and listened, and what remains uncertain. No decoded audio input means
audibility UNVERIFIED. A signed form or detector pass is not proof of listening.
Review the opening as [0.000, 3.000) from the exported first frame, counting
titles and silence. Record the viewer's expectation before the body and the later
payoff time. Approval requires an explicit full-watch/listen attestation bound to
the current run, MP4 digest, reviewer, coverage and decision. A test-only validation
never records customer approval.
REVISE requires a confirmed defect; render a new version while preserving the old
cut. NEEDS_REVIEW covers missing editorial evidence. BLOCKED covers a checker
that cannot run. READY requires all applicable gates and exact-master evidence.
Approve only through the local review form after actual human viewing/listening;
do not manufacture a human sign-off or reuse approval after a brief/hash change.

For a reference-qualified THC series, run the configured reference-edit workflow before sending a master to the human reviewer. Read each failed rule and the scene timecode in reference-feedback.json, edit, then requalify the encoded artifact. Missing or stale evidence keeps the candidate with THC AutoEdit. In Outputs, inspect the matched reference comparison and audition the word, motion and encoded cue together.
