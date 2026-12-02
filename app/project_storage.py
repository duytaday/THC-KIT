"""Measure project storage and prune specific old render bundles from a reviewed plan."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time
from uuid import uuid4

from engine import media

EXPORT_ID = re.compile('[0-9a-f]{32}')
LIVE = {'RUNNING', 'PENDING', 'RENDERING', 'INTERRUPTED'}


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def boundary(root, path):
    root = root.resolve(strict=True)
    if path.is_symlink() or path.is_junction() or path.resolve(strict=True).parent != root:
        raise ValueError('The directory is outside the allowed storage root.')
    return path.resolve(strict=True)


def files(root, *, strict=False):
    for current, dirs, names in os.walk(root, followlinks=False):
        directory = Path(current)
        junctions = [name for name in dirs if (directory/name).is_symlink() or (directory/name).is_junction()]
        dirs[:] = [name for name in dirs if name not in junctions]
        if strict and junctions:
            raise ValueError('The export folder contains a directory link.')
        for name in names:
            file = directory / name
            if file.is_symlink():
                if strict:
                    raise ValueError('The export folder contains an external file link.')
                continue
            yield file


def size(paths, seen=None):
    if seen is None:
        seen = set()
    total = 0
    for file in paths:
        stat = file.stat()
        key = (stat.st_dev, stat.st_ino)
        if not stat.st_ino or key not in seen:
            seen.add(key)
            total += stat.st_size
    return total


def references(value, keys):
    if isinstance(value, dict):
        return any(references(child, keys) for child in value.values())
    if isinstance(value, list):
        return any(references(child, keys) for child in value)
    return isinstance(value, str) and value in keys


def protected(data, entry, newest, dropping=frozenset()):
    identity = entry['id']
    if identity in newest or entry['verdict'] == 'READY':
        return 'Current aspect ratio or approved export.'
    if any(references(run, {identity}) for run in data.get('auto_runs', {}).values() if run.get('status') in LIVE):
        return 'Referenced by an unfinished run.'
    keys = {identity}
    if not any(other['id'] not in dropping | {identity}
               and other.get('sha256') == entry.get('sha256') and not other.get('storage_removed')
               for other in data['exports']):
        if entry.get('sha256'):
            keys.add(entry['sha256'])
    for group, payload in data.items():
        if group not in ('exports', 'auto_runs') and references(payload, keys):
            return 'Used by ' + group + '.'
    return ''


def latest(data):
    return set({(entry['job'], entry.get('output_profile', '9:16')): entry['id']
                for entry in data['exports'] if not entry.get('storage_removed')}.values())


def export_dir(root, entry):
    if not EXPORT_ID.fullmatch(entry['id']):
        raise ValueError('Invalid export ID.')
    parent = boundary(root, root / 'exports')
    target = boundary(parent, parent / entry['id'])
    if Path(entry['folder']).resolve(strict=True) != target:
        raise ValueError('Saved export path differs from the expected version folder.')
    return target


# Renderer-owned working copies, scoped to the bundle just saved.
# Preview videos, explicit reproducibility renders and audition files are outputs.
RENDER_INTERMEDIATES = tuple(map(Path, (
    'picture-and-voice.mov',
    'mixed.mov',
    'rejected-cache-master.mp4',
    'caption-prefix/edit.mp4',
    'caption-prefix/video.mp4',
    'caption-prefix/tail.mp4',
    'caption-prefix/joined.mp4',
)))


def regular_file(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('File is not a regular local file.')
    return info


def cleanup_render_intermediates(root, entry):
    """Release scratch video after the exact master passed QC and was registered."""
    if entry['verdict'] not in {'NEEDS_REVIEW', 'READY'}:
        return
    verified = entry.get('technical', {}).get('verified', {})
    if not verified.get('full_decode') or verified.get('sha256') != entry['sha256']:
        return
    folder = export_dir(root, entry)
    removed, skipped = [], []
    candidates = []
    for relative in RENDER_INTERMEDIATES:
        path = folder / relative
        try:
            if path.parent != folder:
                boundary(folder, path.parent)
            info = regular_file(path)
            if info.st_nlink != 1:
                raise ValueError('File has another hard link.')
            candidates.append((relative, path, info))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as error:
            skipped.append({'path': relative.as_posix(), 'reason': str(error)})
    if candidates:
        master = folder / 'edit.mp4'
        regular_file(master)
        if media.sha(master) != entry['sha256']:
            raise ValueError('Master no longer matches the verified export.')
        for relative, path, info in candidates:
            try:
                ensure_idle((path,))
                if regular_file(path) != info:
                    raise ValueError('File changed after inspection.')
                path.unlink()
                removed.append({'path': relative.as_posix(), 'logical_bytes': info.st_size})
            except (OSError, ValueError) as error:
                skipped.append({'path': relative.as_posix(), 'reason': str(error)})
    if removed or skipped:
        media.write_json(folder / 'render-cleanup.json', {
            'export_sha256': entry['sha256'],
            'removed': removed,
            'skipped': skipped,
        })


def report(root, project=None):
    data = read(root / 'workspace.json')
    totals, counts = defaultdict(lambda: defaultdict(int)), defaultdict(int)
    newest = latest(data)
    versions = []
    seen = set()
    for asset in data['assets'].values():
        if asset.get('project_collection') and asset.get('path'):
            path = Path(asset['path'])
            if path.is_file():
                totals[asset['project_collection']]['project_media_bytes'] += size((path,), seen)
    for job_id, job in data['jobs'].items():
        group = job.get('collection') or 'Unassigned'
        asset = data['assets'].get(job_id, {})
        original = Path(asset['path']) if asset.get('path') else None
        if original and original.is_file():
            totals[group]['source_bytes'] += size((original,), seen)
    for entry in data['exports']:
        job = data['jobs'][entry['job']]
        group = job.get('collection') or 'Unassigned'
        counts[entry['job']] += 1
        if project is not None and group != project:
            continue
        posted = entry.get('posted_cleanup')
        if entry.get('storage_removed') and not posted:
            continue
        try:
            folder = export_dir(root, entry)
        except (OSError, ValueError):
            continue
        content = list(files(folder))
        bytes_ = size(content, seen)
        if posted:
            totals[group]['posted_retained_bytes'] += bytes_
            totals[group]['posted_reclaimed_bytes'] += posted['reclaimed_bytes']
            totals[group]['render_bytes'] += bytes_
            continue
        reason = protected(data, entry, newest)
        totals[group]['render_bytes'] += bytes_
        if not reason:
            totals[group]['candidate_bytes'] += bytes_
        versions.append(dict(id=entry['id'], project=group, name=data['assets'][entry['job']]['name'],
                             version=f"v{counts[entry['job']]:03}", profile=entry.get('output_profile','9:16'),
                             sha256=entry['sha256'], bytes=size(content), files=len(content),
                             folder=str(folder), protected=reason))
    posted = [entry['posted_cleanup'] for entry in data['exports'] if entry.get('posted_cleanup')
              and (project is None or (data['jobs'][entry['job']].get('collection') or 'Unassigned') == project)]
    return {'workspace': str(root), 'units': 'logical bytes', 'posted_cleanup':posted,
            'projects': {k:dict(v) for k,v in totals.items() if project is None or k == project},
            'exports':versions, 'drive_free_bytes':shutil.disk_usage(root).free}


def ensure_idle(paths):
    if os.name != 'nt':
        return
    import ctypes
    from ctypes import wintypes
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    open_file = api.CreateFileW
    open_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                          wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    open_file.restype = wintypes.HANDLE
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    bad_handle = ctypes.c_void_p(-1).value
    for file in paths:
        handle = open_file(str(file), 0x80000000, 0, None, 3, 0x80, None)
        if handle == bad_handle:
            raise OSError(f'File in use or unavailable: {file.name} (Windows error {ctypes.get_last_error()})')
        api.CloseHandle(handle)



def posted_file(folder, relative):
    """Only the master and known posting-cache filenames may be reclaimed."""
    parts = Path(relative).parts
    if parts == ('edit.mp4',):
        return folder / parts[0]
    if (len(parts) != 3 or parts[0] != 'posting'
            or not re.fullmatch(r'[0-9a-f]{64}', parts[1])
            or parts[2] not in {'posting.zip', 'posting.sha256'}):
        raise ValueError('Invalid posted cleanup file.')
    posting = boundary(folder, folder / 'posting')
    package = boundary(posting, posting / parts[1])
    return package / parts[2]


def posted_candidates(folder):
    yield 'edit.mp4'
    posting = folder / 'posting'
    if not posting.exists():
        return
    posting = boundary(folder, posting)
    for package in sorted(posting.iterdir()):
        if not re.fullmatch(r'[0-9a-f]{64}', package.name):
            continue
        package = boundary(posting, package)
        for name in ('posting.zip', 'posting.sha256'):
            if (package / name).exists() or (package / name).is_symlink():
                yield f'posting/{package.name}/{name}'


def posted_guard(ws, entry):
    from revisions import Conflict

    if ws.root.drive.upper() != 'D:':
        raise ValueError('Posted cleanup is limited to workspaces on D:.')
    if (ws.evaluation_access.active or ws.auto_run_lock.locked()
            or any(job['status'] in ('Queued', 'Rendering') for job in ws.data['jobs'].values())):
        raise Conflict('Finish rendering or close the evaluation session before reclaiming posted files.')
    keys = {entry['id'], str(Path(entry['folder']) / 'edit.mp4')}
    master = os.path.normcase(str(Path(entry['folder']) / 'edit.mp4'))
    if any(os.path.normcase(asset.get('path') or '') == master for asset in ws.data['assets'].values()):
        raise Conflict('The selected master is still registered as a source asset.')
    if any(references(job.get('settings', {}), keys) for job in ws.data['jobs'].values()):
        raise Conflict('A project setting still uses this export. Keep it until the dependency is replaced.')
    if any(references(run, keys) for run in ws.data.get('auto_runs', {}).values()
           if run.get('status') in LIVE):
        raise Conflict('An unfinished run still uses this export.')


def reclaim_posted(ws, entry):
    """Resume a persisted, exact-file cleanup intent under the workspace and archive locks."""
    receipt = entry['posted_cleanup']
    if receipt['status'] == 'REMOVED':
        return receipt
    posted_guard(ws, entry)
    folder = export_dir(ws.root, entry)
    pending = []
    for item in receipt['files']:
        try:
            path = posted_file(folder, item['path'])
            info = regular_file(path)
            if info.st_nlink != 1 or info.st_size != item['bytes'] or media.sha(path) != item['sha256']:
                raise ValueError('File changed or has another link.')
            ensure_idle((path,))
            path.unlink()
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as error:
            pending.append({'path': item['path'], 'reason': str(error)})
    failures = {row['path'] for row in pending}
    result = {**receipt, 'pending': pending,
              'status': 'PENDING_RECLAIM' if pending else 'REMOVED',
              'reclaimed_bytes': sum(item['bytes'] for item in receipt['files']
                                     if item['path'] not in failures)}
    entry['posted_cleanup'] = result
    try:
        ws.save()
    except BaseException:
        entry['posted_cleanup'] = receipt
        raise
    return result


def mark_posted(ws, body):
    import publish
    from revisions import Conflict

    if (not isinstance(body, dict) or body.get('confirmed') is not True
            or set(body) != {'export', 'sha256', 'package', 'confirmed'}):
        raise ValueError('Confirm that the selected version is already posted.')
    with ws.archive_lock, ws.lock:
        entry = next(e for e in ws.data['exports'] if e['id'] == body['export'])
        if body['sha256'] != entry['sha256']:
            raise Conflict('Reopen the exact export before recording publication.')
        prior = entry.get('posted_cleanup')
        if prior is not None:
            if prior['package'] != body['package']:
                raise Conflict('This export was already marked with another posting selection.')
            return reclaim_posted(ws, entry)
        if entry.get('storage_removed'):
            raise Conflict('This export is already missing local media.')
        posted_guard(ws, entry)
        selected = publish.selection(ws, entry['id'], body['package'])
        if not body['package'] or not selected or selected['id'] != body['package']:
            raise ValueError('Choose the exact saved posting package.')
        folder = export_dir(ws.root, entry)
        approved = []
        for relative in posted_candidates(folder):
            path = posted_file(folder, relative)
            info = regular_file(path)
            checksum = media.sha(path)
            if info.st_nlink != 1 or (relative == 'edit.mp4' and checksum != entry['sha256']):
                raise Conflict('The selected files changed or include a hard link.')
            approved.append(dict(path=relative, bytes=info.st_size, sha256=checksum))
        receipt = dict(schema=1, status='PENDING_RECLAIM', posted_at=time.time(), export=entry['id'],
                       sha256=entry['sha256'], revision=entry['revision'], package=selected['id'],
                       profile=entry.get('output_profile', '9:16'), files=approved, reclaimed_bytes=0)
        entry['posted_cleanup'] = receipt
        entry['storage_removed'] = {'at': receipt['posted_at'], 'reason': 'posted'}
        try:
            ws.save()
        except BaseException:
            del entry['posted_cleanup'], entry['storage_removed']
            raise
        return reclaim_posted(ws, entry)


def resume_posted(ws):
    """Retry confirmed pending cleanups only. Existing historical exports never opt in."""
    import logging

    if ws.root.drive.upper() != 'D:' or ws.evaluation_access.active:
        return
    with ws.archive_lock, ws.lock:
        for entry in ws.data['exports']:
            if entry.get('posted_cleanup', {}).get('status') != 'PENDING_RECLAIM':
                continue
            try:
                reclaim_posted(ws, entry)
            except (OSError, ValueError):
                logging.getLogger(__name__).warning('Posted cleanup still pending for %s', entry['id'], exc_info=True)

def prune(root, plan_path, approved):
    from workspace_session import Session

    expected = read(plan_path)
    cutoff = plan_path.stat().st_mtime_ns
    if Path(expected['workspace']).resolve() != root:
        raise ValueError('The plan is for a different workspace.')
    chosen = {item['id']: item for item in expected['exports'] if item['id'] in approved}
    if set(chosen) != approved:
        raise ValueError('Choose only approved export IDs listed in the measured plan.')
    results = []
    free_before = shutil.disk_usage(root).free
    with Session(root) as ws:
        if ws.evaluation_access.active or any(job['status'] in ('Queued', 'Rendering') for job in ws.data['jobs'].values()):
            raise ValueError('Close the evaluation session or finish the active render before cleanup.')
        records = {row['id']:row for row in ws.data['exports']}
        newest = latest(ws.data)
        for identity, plan in chosen.items():
            entry = records.get(identity)
            try:
                if not entry or entry.get('storage_removed'):
                    raise ValueError('This export no longer matches the plan.')
                reason = protected(ws.data, entry, newest, approved)
                if reason:
                    raise ValueError(reason)
                folder = export_dir(root, entry)
                if folder != Path(plan['folder']).resolve(strict=True):
                    raise ValueError('The approved folder changed.')
                content = list(files(folder, strict=True))
                removed_bytes = size(content)
                if (removed_bytes != plan['bytes'] or len(content) != plan['files']
                        or any(path.stat().st_mtime_ns > cutoff for path in content)):
                    raise ValueError('The approved files changed since measurement.')
                if plan.get('sha256', entry['sha256']) != entry['sha256']:
                    raise ValueError('The approved export hash changed.')
                master = folder / 'edit.mp4'
                if master not in content or media.sha(master) != entry['sha256']:
                    raise ValueError('The master no longer matches its recorded checksum.')
                ensure_idle(content)
                work = boundary(root, root/'work')
                quarantine = work / ('retired-export-' + uuid4().hex)
                folder.rename(quarantine)
                entry['storage_removed'] = {'at':time.time(), 'logical_bytes':removed_bytes}
                try:
                    ws.save()
                except BaseException:
                    del entry['storage_removed']
                    quarantine.rename(folder)
                    raise
                try:
                    shutil.rmtree(boundary(work, quarantine))
                except OSError as err:
                    results.append(dict(id=identity, version=plan['version'], status='PENDING_RECLAIM',
                                        folder=str(quarantine), reason=str(err)))
                    continue
                results.append(dict(id=identity, version=plan['version'], status='REMOVED',
                                    logical_bytes=removed_bytes))
            except (OSError, ValueError) as error:
                results.append(dict(id=identity, version=plan['version'], status='SKIPPED', reason=str(error)))
    return {'results':results, 'drive_free_before':free_before,
            'drive_free_after':shutil.disk_usage(root).free}


def run(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='command', required=True)
    report_parser = actions.add_parser('report', help='Measure source and render usage by project')
    report_parser.add_argument('--workspace', required=True, type=Path)
    report_parser.add_argument('--project')
    cleanup = actions.add_parser('prune', help='Permanently remove only specific approved prior renders')
    cleanup.add_argument('--workspace', required=True, type=Path)
    cleanup.add_argument('--plan', required=True, type=Path)
    cleanup.add_argument('--export', action='append', required=True)
    args = parser.parse_args(argv)
    try:
        root = args.workspace.resolve(strict=True)
        result = (report(root, args.project) if args.command == 'report'
                  else prune(root, args.plan, set(args.export)))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(3, f'THC storage: {error}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if any(row['status'] != 'REMOVED' for row in result.get('results', [])) else 0

