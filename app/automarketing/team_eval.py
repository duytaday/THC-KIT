"""Compare actual team outputs against an independent suite, without changing release decisions."""
from contextlib import closing
from pathlib import Path

from . import autocheck
from .store import Store, digest, load_json


def score(team, cases, capture_path):
    captures = load_json(capture_path)
    outputs = captures.get("outputs", {})
    if not captures.get("skill_version") or set(outputs) != set(cases):
        raise ValueError("Pin one skill version and one real output per case.")
    results = []
    for name, gold in cases.items():
        ref = outputs[name]
        workspace = (Path(capture_path).parent / ref["workspace"]).resolve(strict=True)
        if not (workspace / "marketing.sqlite").is_file():
            raise ValueError("Missing campaign workspace for " + name)
        with closing(Store(workspace)) as store:
            cid, rid = ref["campaign"], ref["version"]
            report = autocheck.inspect(store, cid, rid)
            dest = gold.get("destination")
            if dest and dest not in report["destinations"]:
                raise ValueError("Capture lacks the labeled destination for " + name)
            issues = [f for f in report["feedback"] if f["team"] == team
                      and (not dest or f.get("destination") in (None, dest))]
            if team == "AutoPost":
                folder = store.folder(cid, rid)
                handoff = folder / "autopost-receipt.json"
                receipt = load_json(handoff) if handoff.is_file() else {}
                decision = autocheck.latest(store, cid, rid) or {}
                fingerprint = decision.get("fingerprint")
                if (receipt.get("release") == rid and receipt.get("fingerprint") == fingerprint
                        and autocheck.matches_decision(folder, report, fingerprint)):
                    issues.extend(f for f in receipt.get("handoff_feedback", [])
                                  if not dest or f["destination"] == dest)
                elif not issues:
                    issues.append({"rule":"receipt.current"})
            applied = next(entry for entry in report["teams"] if entry["team"] == team)
            actual = "REWORK" if issues else "NOT_APPLICABLE" if applied["status"] == "NOT_APPLICABLE" else "PASS"
            rules = sorted({f["rule"] for f in issues})
            ok = actual == gold["expected"] and set(gold.get("rules", [])) <= set(rules)
            results.append({"case":name, "split":gold["split"], "version":rid, "asset_sha256":report["asset_sha256"],
                            "observed":actual, "rules":rules, "pass":ok,
                            "false_accept":gold["expected"]=="REWORK" and actual=="PASS"})
    return {"skill":captures["skill_version"], "capture_sha256":digest(captures), "results":results,
            "correct":sum(r["pass"] for r in results)}


def compare(team, suite_path, baseline_path, candidate_path):
    suite = load_json(suite_path)
    cases = suite.get("cases", {})
    if (team not in autocheck.TEAMS or suite.get("team") != team or not cases
            or {x.get("split") for x in cases.values()} != {"development","holdout"}
            or not {"PASS","REWORK"} <= {x.get("expected") for x in cases.values()}
            or any(x["expected"] not in {"PASS","REWORK","NOT_APPLICABLE"} for x in cases.values())):
        raise ValueError("Choose a team and independent labeled cases, with positive, negative and held-out controls.")
    before = score(team, cases, baseline_path)
    after = score(team, cases, candidate_path)
    losses = [b["case"] for b,c in zip(before["results"],after["results"]) if b["pass"] and not c["pass"]]
    passed = all(r["pass"] for r in after["results"]) and not losses
    return {"team":team, "suite_sha256":digest(suite), "baseline":before, "candidate":after, "regressions":losses,
            "passed":passed, "recommendation":"ELIGIBLE_FOR_PILOT" if passed and after["correct"]>before["correct"] else "KEEP_BASELINE"}
