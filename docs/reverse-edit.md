# Reverse Edit

Run `thc style reverse --references DIR --output LAB --group CREATOR_OR_SERIES` for an evidence package. Add `--full` for full shot candidate analysis, `--focus FILE` for denser source-PTS strips around named intervals, or `--asr-workspace WORKSPACE` for configured local ASR. Focus JSON maps a source filename to `[[start,end]]` in source seconds. Existing evidence is keyed by source bytes, tool versions, analysis code and sampling parameters.

Run `thc style inspect --evidence LAB/reference-evidence.json` or filter by `--sha256`. A scene score is a candidate. Mixed-audio measurements never establish human listening, SFX identity or screen action proof.

Supply rules as an array with `id`, `statement`, `trigger`, `counterexample`, `proposal`, `component: "source-comparison@1"`, and `evidence`. Each evidence object has `source_sha256`, `sample_id`, `range`, `kind` and `observed`. Build a candidate with `thc style build --evidence LAB/reference-evidence.json --rules rules.json --preset preset.json --output candidate.json`. Review observed facts and proposed design separately. Import the associated preset through Library, using its name and version for execution.

Run `thc style render-component --props props.json --runtime REMOTION_DIR --browser CHROME_EXE --output component.mp4 --stills`. The shipped SourceComparison composition expects two values of the same unit, labels, title, a source label and an episode-specific reveal frame. Use the current narration and trustworthy data. Missing runtime or missing comparison data calls for keeping the presenter.

Use `thc style apply --inputs SOURCE_DIR --manifest EPISODE_JSON --preset "NAME@1" --workspace WORKSPACE --output DELIVERY`. The manifest uses the existing native auto-edit contract. Store the authored MP4 as an episode-scoped illustration in its components and use the original recording as the episode source. Use `thc resume --run RUN_ID --workspace WORKSPACE` for retry. Run `thc style transfer-eval --result RESULT_JSON --component component.receipt.json --source ORIGINAL_MP4 --previous-sha FIRST_RECORDING_SHA` and inspect the decoded frames. Human review is bound to the actual rendition hash through Outputs and the existing series review workflow.

## Playable reference extraction

Run `thc style extract --evidence LAB/reference-evidence.json --events events.json --workspace WORKSPACE` to make MP4 excerpts and add them to **Library → Thư viện clip tham chiếu**. Use `--output DIR` for a standalone private gallery.

The events file is an array. Each event has `source_sha256`, `range: [start,end]`, `handles: [before,after]`, `scene_role`, `style_cluster`, optional `spoken_context`, and `components`. Each child has a `kind`, `range`, and `purpose`. To crop in encoded frame coordinates supply `region: [x,y,width,height]` in normalized units. To track the same size window, add at least two `track` objects with absolute source seconds `at` and normalized `x,y`. Use measured points around motion extremes and review the result. Mark `overlapping_layers`, `baked_text_or_logo` and `original_background_present` when observed. Missing fields remain unknown.

Use `style build --extraction-library WORKSPACE/reference-library/library.json --extracted-id ID --preview EQUIVALENT_RECEIPT --transfer NEW_PAYLOAD_RECEIPT` with the usual build flags to bind the reconstructed candidate to the actual extracted clip and both rendered payloads. This preserves lineage and marks the new pack pending review.

The first slice supports a single data-comparison reconstruction and 9:16 transfer. Research observations need an editorial decision before execution. Candidate creation does not start training, publish evidence, or lock a style. Keep references, evidence and original media in private workspace storage.
