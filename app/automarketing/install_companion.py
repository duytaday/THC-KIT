"""Install the checked handoff at the companion's enqueue and submit boundaries."""
import argparse
import json
import os
import sys
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent
IMPORT = "import {verifyAutoCheck} from './automarketing-gate.mjs';\nexport {autoCheckVersion} from './automarketing-gate.mjs';\n"
# Keep the calendar and the audit on the companion's own caption, credit and topic rules.
NEWS_EDITORIAL = """export async function inspectMarketNewsCopy(draft) {
  if (draft.format !== 'image' || !draft.marketNews) throw new Error('Cần bản tin ảnh.');
  const editorial = {};
  for (const platform of ['facebook_page', 'tiktok']) {
    editorial[platform] = {...reviewEditorial(autoContentCaption(draft, platform), platform, draft.topic ?? draft.title),
      title: platform === 'tiktok' ? draft.channelCopy[platform].title ?? draft.title : null};
  }
  return {editorial, currentLogoSha256: await hashFile(newsLogo)};
}

"""
SUBMISSION_PREVIEW = """export async function inspectPostingSubmission(calendar, key, file) {
  const preview = structuredClone(calendar);
  const {post, target} = findTarget(preview, key);
  return prepareSubmission(preview, post, target, file);
}

"""
PATCH = [
    ("import {lstat}", IMPORT + "import {lstat}"),
    ("cutroomDraft: post.cutroomDraft, cutroomReport:", "autoCheck: post.autoCheck, cutroomDraft: post.cutroomDraft, cutroomReport:"),
    ("cutroomDraft, cutroomReport: cutroom?.reportPath, targets};\n  return updateState(calendar => {",
     "autoCheck: input.autoCheck, cutroomDraft, cutroomReport: cutroom?.reportPath, targets};\n  return updateState(async calendar => {"),
    ("    const prior = calendar.posts.find(existing => existing.id === id);\n    const requiresMusic",
     "    await verifyAutoCheck(post,file);\n    const prior = calendar.posts.find(existing => existing.id === id);\n    const requiresMusic"),
    ("    if (requiresMusic && cutroom?.preserveMaster) {",
     "    if (requiresMusic && post.autoCheck) throw new Error('AutoCheck: cần phiên bản có bằng chứng cho bản phối theo lịch.');\n    if (requiresMusic && cutroom?.preserveMaster) {"),
    ("function postDetails(post) {","function hasAutoCheckSlots(calendar,target) {\n  return (calendar.accounts || []).some(a => a.dailySlots?.length && postingDestination(calendar,a) === postingDestination(calendar,target));\n}\n\nfunction postDetails(post) {"),
    ("    if (priorInput && JSON.stringify(postDetails(priorInput)) === JSON.stringify(postDetails(post))) return calendar;",
     """    if (priorInput && post.autoCheck && priorInput.autoCheck &&
        JSON.stringify({...postDetails(priorInput),autoCheck:undefined}) === JSON.stringify({...postDetails(post),autoCheck:undefined})) {
      if (prior.targets.every(t => t.status === 'ready')) {
        prior.autoCheck = post.autoCheck;
        for (const t of prior.targets) {
          if (!t.publishAt && hasAutoCheckSlots(calendar,t)) {
            t.publishAt = nextPostingSlot(calendar,t);
            verifyPostingSlot(calendar,t,t.publishAt);
          }
        }
      }
      return calendar;
    }
    if (priorInput && JSON.stringify(postDetails(priorInput)) === JSON.stringify(postDetails(post))) return calendar;"""),
    ("      if (!post.cutroomDraft) {", "      if (!post.cutroomDraft && (!post.autoCheck || target.publishAt || hasAutoCheckSlots(calendar,target))) {"),
    ("async function prepareSubmission(calendar, post, target) {",
     "async function prepareSubmission(calendar, post, target, file) {\n  await verifyAutoCheck(post,file,target,true);"),
    ("await prepareSubmission(calendar, post, target);","await prepareSubmission(calendar, post, target, file);"),
    ("await prepareSubmission(current, post, target);","await prepareSubmission(current, post, target, file);"),
    ("export async function recordPostingStatus(", SUBMISSION_PREVIEW + "export async function recordPostingStatus("),
]
DISPATCH_PATCH = [
    ("  await verifyAutoCheck(post,file,target,true);",
     "  const amosDispatch = await verifyAutoCheck(post,file,target,true);"),
    ("  target.submissionLocation = postingLocation(calendar, target);\n}",
     "  target.submissionLocation = postingLocation(calendar, target);\n  return amosDispatch;\n}"),
    ("    if (status === 'submitting') await prepareSubmission(calendar, post, target, file);",
     "    const amosDispatch = status === 'submitting' ? await prepareSubmission(calendar, post, target, file) : undefined;"),
    ("target.history.push({status, note: detail, url: link, recordedAt: new Date().toISOString()});",
     "target.history.push({status, note: detail, url: link, recordedAt: new Date().toISOString(), ...(amosDispatch ? {amosDispatch} : {})});"),
    ("    await prepareSubmission(current, post, target, file);",
     "    const amosDispatch = await prepareSubmission(current, post, target, file);"),
    ("recordedAt: new Date().toISOString()});\n    return current;\n  }, file, emptyCalendar);\n  const {post, target} = findTarget(calendar, key);",
     "recordedAt: new Date().toISOString(), ...(amosDispatch ? {amosDispatch} : {})});\n    return current;\n  }, file, emptyCalendar);\n  const {post, target} = findTarget(calendar, key);"),
]

def replace_file(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
        name = Path(out.name)
        out.write(data)
    try:
        os.replace(name,path)
    finally:
        name.unlink(missing_ok=True)

def pending_changes(root):
    """Calculate the complete integration update without touching the checkout."""
    src = Path(root).resolve(strict=True)/"src"
    target = src/"posting-calendar.mjs"
    gate = src/"automarketing-gate.mjs"
    data = target.read_bytes()
    source = data.decode("utf-8").replace("\r\n","\n")
    content = src/"autocontent.mjs"
    content_data = content.read_bytes()
    content_source = content_data.decode("utf-8").replace("\r\n","\n")
    news_anchor = "export async function reviewMarketNews("
    if NEWS_EDITORIAL not in content_source and content_source.count(news_anchor) != 1:
        raise ValueError("Unknown AutoContent market news integration point.")
    content_updated = content_source if NEWS_EDITORIAL in content_source else content_source.replace(news_anchor, NEWS_EDITORIAL+news_anchor, 1)
    # Recognize both the original hook and its newer slot check when updating or reinstalling.
    slot = "            verifyPostingSlot(calendar,t,t.publishAt);"
    checked_slot = slot + "\n            await verifyAutoCheck(prior,file);"
    updated = source.replace(checked_slot, slot)
    # Reinstalling an already instrumented checkout starts from the same anchor form.
    for old,new in reversed(DISPATCH_PATCH):
        updated = updated.replace(new, old)
    for old,new in [*PATCH, *DISPATCH_PATCH]:
        if new in updated:
            continue
        if updated.count(old) != 1:
            raise ValueError("Unknown companion integration point: "+old[:65])
        updated = updated.replace(old,new,1)
    if updated.count(slot) != 1:
        raise ValueError("Unknown AutoPost retry slot integration point.")
    updated = updated.replace(slot, checked_slot, 1)
    changes = {}
    if content_updated != content_source:
        changes[content] = content_updated.replace("\n","\r\n" if b"\r\n" in content_data else "\n").encode()
    code = (HERE/"companion_gate.mjs").read_bytes()
    if not gate.exists() or gate.read_bytes()!=code:
        changes[gate] = code
    config = src/"automarketing-grader.json"
    settings = {"graderDirectory": str(HERE), "pythonExecutable": sys.executable}
    try:
        current = json.loads(config.read_text(encoding="utf-8"))
    except (FileNotFoundError, UnicodeError, json.JSONDecodeError):
        current = None
    if current != settings:
        changes[config] = json.dumps(settings, ensure_ascii=False, indent=2).encode("utf-8")
    if updated != source:
        changes[target] = updated.replace("\n","\r\n" if b"\r\n" in data else "\n").encode()
    return changes


def install(root):
    for path, data in pending_changes(root).items():
        replace_file(path, data)
    return str(Path(root).resolve() / "src" / "posting-calendar.mjs")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("checkout",type=Path)
    print(install(parser.parse_args().checkout))
