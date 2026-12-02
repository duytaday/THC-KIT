"""Local, immutable A/B pairs with a shared playback clock."""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile
import time

from engine import media
from revisions import digest

PAIR_ID = re.compile(r'[0-9a-f]{32}')
SHA = re.compile(r'[0-9a-f]{64}')
OPTIONS = ('a', 'b')
SCHEMA = 'thc-output-comparison/1'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def contained(path, root):
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError('Comparison media must stay inside its workspace.')
    return resolved


def cut(root, export_id):
    if not PAIR_ID.fullmatch(export_id) or (root / 'evaluation-access.json').is_file():
        raise ValueError('Choose a regular workspace export.')
    state = read(root / 'workspace.json')
    export = next((row for row in state['exports'] if row['id'] == export_id), None)
    if not export:
        raise ValueError('The selected export does not exist.')
    asset = state['assets'][export['job']]
    exports = contained(root / 'exports', root)
    folder = contained(exports / export_id, exports)
    file = contained(Path(export['folder']) / 'edit.mp4', folder)
    metadata = export.get('technical', {})
    verified = metadata.get('verified', {})
    checksum = export.get('sha256', '')
    source = metadata.get('source_sha256')
    clock = metadata.get('time_map_source_in_out_master_in')
    if (not clock or source != asset.get('source_sha256') or not SHA.fullmatch(source or '')
            or not SHA.fullmatch(checksum) or verified.get('sha256') != checksum
            or verified.get('full_decode') is not True):
        raise ValueError('Both cuts need verified media bytes and a source-to-master time map.')
    if export['verdict'] not in ('NEEDS_REVIEW', 'READY'):
        raise ValueError('Choose cuts that completed technical QC.')
    return dict(file=file, source=source, sha256=checksum, clock=clock,
                duration=export['duration'], frames=verified['frames'],
                profile=export.get('output_profile', '9:16'),
                dimensions=[verified['width'], verified['height']])


def same_clock(a, b):
    for key in ('source', 'clock', 'duration', 'frames', 'profile', 'dimensions'):
        if a[key] != b[key]:
            raise ValueError('A and B must have the same original recording, aspect ratio and timeline.')
    if a['sha256'] == b['sha256']:
        raise ValueError('A and B contain identical MP4 bytes.')


def attach(root, source_job, versions, labels):
    a, b = versions
    same_clock(a, b)
    if (root / 'evaluation-access.json').is_file():
        raise ValueError('Comparison imports are unavailable in an evaluation workspace.')
    for label in labels:
        if not isinstance(label, str) or not label.strip() or len(label) > 60:
            raise ValueError('Enter comparison labels of up to 60 characters.')
    state = read(root / 'workspace.json')
    asset = state['assets'].get(source_job, {})
    if source_job not in state['jobs'] or asset.get('source_sha256') != a['source']:
        raise ValueError('The pair does not belong to this project recording.')
    pair_id = digest([source_job, a['sha256'], b['sha256'], labels])[:32]
    folder = root / 'comparisons'
    folder.mkdir(exist_ok=True)
    folder = contained(folder, root)
    entry = dict(schema=SCHEMA, id=pair_id, job=source_job, source_sha256=a['source'],
                 profile=a['profile'], duration=a['duration'], created=time.time(),
                 arms={key: dict(label=label.strip(), sha256=row['sha256'])
                       for key, row, label in zip(OPTIONS, versions, labels)})
    (root / 'work').mkdir(exist_ok=True)
    destination = folder / pair_id
    # Publish the two verified copies and their manifest together.
    with tempfile.TemporaryDirectory(dir=root / 'work', prefix='comparison-') as scratch:
        staging = Path(scratch) / pair_id
        staging.mkdir()
        for arm, row in zip(OPTIONS, versions):
            output = staging / (arm + '.mp4')
            shutil.copyfile(row['file'], output)
            if media.sha(output) != row['sha256']:
                raise ValueError('A source MP4 no longer matches the verified render.')
        (staging / 'pair.json').write_text(json.dumps(entry, ensure_ascii=False), encoding='utf-8')
        try:
            staging.rename(destination)
        except OSError:
            if not destination.is_dir():
                raise
            previous = read(contained(destination / 'pair.json', folder))
            if (previous['arms'] != entry['arms'] or previous['job'] != source_job
                    or any(media.sha(contained(destination / f'{key}.mp4', folder))
                           != entry['arms'][key]['sha256'] for key in OPTIONS)):
                raise ValueError('The existing comparison conflicts with this import.')
            return previous
    return entry


def lookup(ws, pair_id):
    if ws.evaluation_access.active or not PAIR_ID.fullmatch(pair_id):
        raise FileNotFoundError(pair_id)
    root = contained(ws.root / 'comparisons', ws.root)
    path = contained(root / pair_id / 'pair.json', root)
    pair = read(path)
    asset = ws.data['assets'].get(pair['job'], {})
    if (pair['schema'] != SCHEMA or pair['id'] != pair_id or pair['job'] not in ws.data['jobs']
            or asset.get('source_sha256') != pair['source_sha256']):
        raise FileNotFoundError(pair_id)
    return pair


def snapshot(ws):
    root = ws.root / 'comparisons'
    if ws.evaluation_access.active or not root.is_dir():
        return []
    pairs = []
    for child in root.iterdir():
        if PAIR_ID.fullmatch(child.name):
            try:
                pairs.append(lookup(ws, child.name))
            except (OSError, ValueError, KeyError):
                continue
    return sorted(pairs, key=lambda pair: pair['created'], reverse=True)


def player_file(ws, pair_id, arm):
    if arm not in OPTIONS:
        raise FileNotFoundError(arm)
    lookup(ws, pair_id)
    root = contained(ws.root / 'comparisons', ws.root)
    return contained(root / pair_id / (arm + '.mp4'), root)


def run(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--source', required=True)
    for arm in OPTIONS:
        parser.add_argument(f'--{arm}-workspace', required=True, type=Path)
        parser.add_argument(f'--{arm}-export', required=True)
        parser.add_argument(f'--{arm}-label', default=arm.upper())
    args = parser.parse_args(argv)
    try:
        pair = attach(args.workspace.resolve(strict=True), args.source,
                      (cut(args.a_workspace.resolve(), args.a_export),
                       cut(args.b_workspace.resolve(), args.b_export)),
                      (args.a_label, args.b_label))
    except (ValueError, KeyError, OSError) as error:
        parser.exit(3, f'THC compare: {error}\n')
    print(json.dumps(pair, ensure_ascii=False, indent=2))
    return 0

