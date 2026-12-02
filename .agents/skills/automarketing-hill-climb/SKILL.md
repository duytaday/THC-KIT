---
name: automarketing-hill-climb
description: Improve one AutoMarketing team skill or quality rule using a fixed development set, unchanged acceptance criteria, a separate regression set, and an offline campaign replay. Use after a repeated AutoCheck failure or before promoting an editing or editorial change.
---

# Improve one team skill

Start with `feedback --campaign CAMPAIGN --team TEAM`. Pick one repeated failure. Record the rule, affected scene or channel, the expected behavior, the current skill version and the proposed single change.

Run `autocheck-eval` to establish a baseline. For a rule change under development, use `autocheck-eval --candidate PATH`. To compare an installed change against its archived rules, use `autocheck-eval --baseline-rules PRIOR.py`. Both paths must be trusted local rule modules. Read `improvements`, `regressions` and `false_accepts` in the report and retain both rule hashes. For AutoContent, collect actual outputs from the old and new skill on the same four tasks. Keep the original texts and titles in each capture. Run `autocheck-eval --skill-pair OLD.json NEW.json`. The capture schema has `skill_version` and `outputs` keyed by task. Each task contains its actual `caption` and YouTube `title` when applicable. The four public calibration tasks are in `automarketing/autocheck_eval.py`.

For any of the seven teams, run the edited skill on the same isolated inputs. Capture before/after workspace, campaign and version per case. A separate evaluator labels the suite before looking at the outputs. Run `autocheck-eval --team TEAM --team-pair SUITE.json OLD.json NEW.json` to revalidate real artifacts. The acceptance harness writes examples of all three files. Include positive and negative controls plus a held-out case. Record latency and extra render cost. Run the full workflow on a separate episode before promotion.

Keep the better candidate only when the target issue improves, every previously passing control still passes and no false acceptance is introduced. A tie keeps the incumbent. Limit each experiment to three single-change attempts, then route unresolved failures to the owning team. A candidate marked eligible can enter an isolated pilot. Record the successful pilot, retained baseline, new version and rollback reference in the normal release process. Publishing, spend and training are separate operations.
