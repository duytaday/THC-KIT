"""Enroll an existing AutoPost calendar explicitly. Only accounts declared by the campaign are covered."""
from pathlib import Path

from .production import render_lock
from .store import atomic_json, load_json


def calendar_file(store,cid):
    path=store.folder(cid)/"autopost-binding.json"
    if not path.is_file():
        return store.root/"companion"/cid/"autopost-drafts.json"
    return Path(load_json(path)["calendar"])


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
    local={"calendar":str(file),"campaign":cid,"workspace":str(store.root),"destinations":brief["destinations"]}
    if path.exists() and load_json(path)!=local:
        raise ValueError("This campaign is already attached to another calendar.")
    if any(store.folder(cid).glob("versions/*/autopost-receipt.json")) and not path.exists():
        raise ValueError("Enrol before the first handoff. This campaign already owns calendar rows.")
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
    if apply:
        # Serialize registrations across multiple workspaces using this same calendar.
        with render_lock(file.parent/(file.name+".autocheck-lock")):
            atomic_json(policy_path,updated())
            atomic_json(path,local)
    return {**local,"applied":apply,"existing_rows_without_receipt":existing}
