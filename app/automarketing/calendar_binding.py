"""Enroll an existing AutoPost calendar explicitly. Only accounts declared by the campaign are covered."""
from pathlib import Path

from .production import render_lock
from .store import atomic_json, load_json


def calendar_file(store,cid):
    path=store.folder(cid)/"autopost-binding.json"
    if not path.is_file():
        return store.root/"companion"/cid/"autopost-drafts.json"
    return Path(load_json(path)["calendar"])


def workspace_draft_calendar(store, cid):
    """Reject calendars that could assign a publication time while adding a draft."""
    folder = store.folder(cid)
    path = store.root / "companion" / cid / "autopost-drafts.json"
    if ((folder / "autopost-binding.json").exists() or path.resolve() != path
            or path.with_name(path.name + ".autocheck.json").exists()):
        raise ValueError("Batch draft staging requires the isolated workspace calendar.")
    if path.is_file():
        state = load_json(path)
        if (any(account.get("dailySlots") for account in state.get("accounts", []))
                or any(t["status"] not in {"ready", "awaiting_review"} or t.get("publishAt") or t.get("history")
                       for post in state["posts"] for t in post["targets"])):
            raise ValueError("The workspace calendar already contains scheduling settings or publication activity.")
    return path


def draft_handoffs(store, cid, bound=None):
    """Prove any earlier handoffs are unsubmitted drafts in this workspace."""
    from .reconciliation import calendar_index

    receipts = sorted(store.folder(cid).glob("versions/*/autopost-receipt.json"))
    isolated = store.root / "companion" / cid / "autopost-drafts.json"
    if isolated.with_name(isolated.name + ".autocheck.json").exists():
        raise ValueError("The draft calendar has external enrollment. Reconcile it before binding another calendar.")
    entries = {}
    if isolated.is_file():
        _, entries = calendar_index(isolated)
    identified = {}
    for file in receipts:
        receipt = load_json(file)
        version = file.parent.name
        source = Path(receipt["calendar"]).resolve()
        if receipt["release"] != version or store.release(cid, version)["sha"] != receipt.get("sha256"):
            raise ValueError("An earlier handoff no longer matches its release.")
        if bound and source == bound:
            continue
        if source != isolated:
            raise ValueError("Existing handoff is not a draft in this workspace.")
        for saved in receipt["rows"]:
            key = saved["key"]
            entry = entries.get(key)
            if not entry:
                raise ValueError("A prior draft is missing from the workspace calendar.")
            post, target = entry
            if (post.get("autoCheck") != {"campaign":cid,"version":version,"fingerprint":receipt["fingerprint"]}
                    or target["platform"] != saved["platform"] or target["account"] != saved["account"]
                    or target["status"] not in {"ready", "awaiting_review"}
                    or target.get("publishAt") or target.get("authorization") or target.get("history")):
                raise ValueError("An earlier handoff has a schedule, activity or mismatched evidence.")
            identified[key] = version
    if not bound and set(entries) != set(identified):
        raise ValueError("The workspace calendar has untracked drafts. Reconcile before binding.")
    return sorted(set(identified.values()))


def bind(store,cid,file,apply=False):
    brief=store.campaign(cid)
    if brief.get("kind")!="CAMPAIGN_BRIEF":
        raise ValueError("Only an explicit CAMPAIGN_BRIEF can enroll a publisher calendar.")
    file=Path(file).resolve(strict=True)
    if not file.is_file() or file.suffix.lower()!=".json":
        raise ValueError("Choose an existing native AutoPost calendar JSON.")
    state=load_json(file)
    if not isinstance(state,dict) or not isinstance(state.get("posts"),list):
        raise ValueError("The chosen file is not an AutoPost calendar.")
    path=store.folder(cid)/"autopost-binding.json"
    if file == store.root / "companion" / cid / "autopost-drafts.json":
        raise ValueError("Select a separate AutoPost calendar for deployment.")
    local={"calendar":str(file),"campaign":cid,"workspace":str(store.root),"destinations":brief["destinations"]}
    if path.exists() and load_json(path)!=local:
        raise ValueError("This campaign is already attached to another calendar.")
    policy_path=file.with_name(file.name+".autocheck.json")
    def updated():
        policy=load_json(policy_path) if policy_path.exists() else {"schema":1,"campaigns":{}}
        if policy.get("schema")!=1 or not isinstance(policy.get("campaigns"),dict):
            raise ValueError("Unrecognized calendar policy.")
        if cid in policy["campaigns"] and policy["campaigns"][cid]!=local:
            raise ValueError("Campaign ID belongs to a different registered workspace.")
        policy["campaigns"][cid]=local
        return policy
    updated()
    existing=sum(1 for p in state["posts"] for t in p.get("targets",[]) if
                 t.get("platform","")+":"+t.get("account","") in local["destinations"] and
                 t.get("status") in {"ready","awaiting_review"} and not p.get("autoCheck"))
    drafts = []
    if apply:
        # Serialize registrations across multiple workspaces using this same calendar.
        with render_lock(file.parent/(file.name+".autocheck-lock")), store.tx():
            if path.exists() and load_json(path) != local:
                raise ValueError("This campaign is already attached to another calendar.")
            drafts = draft_handoffs(store, cid, file if path.exists() else None)
            atomic_json(policy_path,updated())
            atomic_json(path,local)
    else:
        drafts = draft_handoffs(store, cid, file if path.exists() else None)
    return {**local,"applied":apply,"existing_rows_without_receipt":existing,
            "draft_versions_to_recheck":drafts}
