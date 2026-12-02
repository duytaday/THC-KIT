
"""Version-bound annotations and explicitly curated, structured style memory."""
import math
import re
from pathlib import Path
from uuid import uuid4

from engine import media
from engine.edit import FPS
import playhead
from revisions import Conflict, digest
from style_catalog import DEFAULT_CREATOR, DOMAINS, DOMAIN_GUIDES, for_job, scope

VERSION = 1
GOALS = ('readability', 'clarity', 'pace', 'emphasis', 'source_grounding')
ELEMENT_ACTIONS = {
    'caption': ('caption',),
    'broll': ('broll', 'presenter'),
    'presenter': ('presenter',),
    'motion': ('region_emphasis',),
    'brand': ('region_emphasis',),
    'demo': (),
    'other': ('region_emphasis',),
}
TREATMENTS = {
    'caption': 'correct_one_cue_preserve_meaning_and_timing',
    'broll': 'use_assigned_illustration_matching_the_passage',
    'presenter': 'keep_speaker_when_cutaway_does_not_help',
    'region_emphasis': 'animate_outline_at_selected_graphic',
}


def position(pin):
    if not isinstance(pin, dict) or set(pin) != {'x', 'y'}:
        raise ValueError('Pin a point on the picture.')
    if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1
           for v in pin.values()):
        raise ValueError('The pin must be inside the picture.')
    return {k: round(v, 6) for k, v in pin.items()}



def region_geometry(region):
    if not isinstance(region, dict) or set(region) != {'x', 'y', 'w', 'h'}:
        raise ValueError('Draw a region on the picture.')
    if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1
           for v in region.values()):
        raise ValueError('Keep the region inside the picture.')
    x, y, w, h = (region[key] for key in ('x', 'y', 'w', 'h'))
    if min(w, h) < .01 or x + w > 1 + 1e-8 or y + h > 1 + 1e-8:
        raise ValueError('Keep the region inside the picture and select a visible area.')
    x, y = round(x, 6), round(y, 6)
    return dict(x=x, y=y, w=round(min(w, 1-x), 6), h=round(min(h, 1-y), 6))


def ass_time(value):
    hours, minutes, seconds = value.split(':')
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def layout_regions(file, seconds):
    """Estimate hit areas around visible positioned text using the rendered ASS track."""
    if not file.is_file():
        return []
    width, height = 1080, 1920
    fonts = {}
    labels = {'Cue':'caption', 'Title':'motion', 'Badge':'motion'}
    result = []
    for line in file.read_text(encoding='utf-8-sig').splitlines():
        if line.startswith('PlayResX:'):
            width = int(line.split(':', 1)[1])
        elif line.startswith('PlayResY:'):
            height = int(line.split(':', 1)[1])
        elif line.startswith('Style: '):
            fields = line[7:].split(',')
            fonts[fields[0]] = float(fields[2])
        elif line.startswith('Dialogue: '):
            fields = line[10:].split(',', 9)
            if len(fields) != 10:
                continue
            kind = labels.get(fields[3])
            if not kind or not ass_time(fields[1]) <= seconds < ass_time(fields[2]):
                continue
            body = fields[9]
            center = re.search(r'\\pos\((\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)\)', body)
            if not center:
                continue
            cx, cy = map(float, center.groups())
            lines = re.sub(r'\{[^}]*\}', '', body).split(r'\N')
            font = fonts.get(fields[3], 56)
            # This covers the rendered text and a little click padding.
            box_w = min(width, max(.12 * width, max(map(len, lines)) * font * .63 + 28))
            box_h = min(height, max(.048 * height, len(lines) * font * 1.22 + 16))
            x, y = max(0, cx-box_w/2), max(0, cy-box_h/2)
            right, bottom = min(width, cx+box_w/2), min(height, cy+box_h/2)
            if right-x >= .01 * width and bottom-y >= .01 * height:
                result.append({'kind': kind, 'region': region_geometry(
                    dict(x=x/width, y=y/height, w=(right-x)/width, h=(bottom-y)/height))})
    # Captions are the top layer when newly rendered text intersects the title.
    return sorted(result, key=lambda item: item['kind'] != 'caption')


def regions(ws, request):
    with ws.lock:
        entry, job, profile, frame = playhead.anchor(
            ws.data, request['export'], request['sha256'], request['at'])
        try:
            boxes = layout_regions(Path(entry['folder']) / 'captions.ass', frame / FPS)
        except (ValueError, OSError):
            boxes = []
        editing_scope = for_job(ws.data, job)
        return {'regions': boxes, 'domain': editing_scope['domain'], 'topic': editing_scope['topic']}


def create(ws, request):
    with ws.lock:
        entry, job, profile, frame = playhead.anchor(
            ws.data, request['export'], request['sha256'], request['at'])
        kind = request.get('kind')
        defaults = for_job(ws.data, job)
        editing_scope = scope(defaults['creator'], request.get('domain', defaults['domain']),
                              request.get('topic', defaults['topic']))
        text = request.get('text')
        goal = request.get('goal', 'clarity')
        if goal not in GOALS:
            raise ValueError('Choose an editing goal.')
        if not isinstance(kind, str) or kind not in ELEMENT_ACTIONS:
            raise ValueError('Choose what you marked on the picture.')
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            raise ValueError('Enter an annotation of up to 2000 characters.')
        region = region_geometry(request['region']) if 'region' in request else None
        origin = request.get('region_origin', 'point')
        if origin not in ('layout', 'point', 'drag'):
            raise ValueError('Invalid region selection method.')
        pin = position({'x': region['x'] + region['w']/2, 'y': region['y'] + region['h']/2}
                       if region else request.get('pin'))
        if region and origin == 'layout':
            boxes = regions(ws, request)['regions']
            if not any(box['region'] == region for box in boxes):
                raise Conflict('The suggested region changed. Select it again.')
        if media.sha(Path(entry['folder']) / 'edit.mp4') != entry['sha256']:
            raise Conflict('Reopen the exact export in Outputs.')
        context = None
        blocked = ''
        if ELEMENT_ACTIONS[kind]:
            try:
                context = playhead.target(ws.data, entry['id'], entry['sha256'], request['at'])
            except ValueError as error:
                blocked = str(error)
        else:
            blocked = 'Annotation only. Open the corresponding tool for this element.'
        if kind in ('motion', 'brand', 'other') and region is None:
            blocked = 'Draw a region to apply a graphic effect.'
        cue = None
        if kind == 'caption' and context:
            if len(context['cues']) == 1:
                cue = context['cues'][0]['index']
            else:
                blocked = 'This frame does not resolve to one visible timed caption.'
        if kind == 'broll' and context and 'illustration or demo' not in context['timeline_layers']:
            blocked = 'No B-roll is bound to this frame.'
        if kind == 'presenter' and context and context['timeline_layers']:
            blocked = 'This frame contains a separate layer. Mark that element instead.'
        record = dict(id=uuid4().hex, schema=VERSION, job=job['id'], export=entry['id'],
                      sha256=entry['sha256'], revision=entry['revision'], profile=profile,
                      at=request['at'], frame=frame, pin=pin, kind=kind, cue=cue,
                      source_seconds=context['source_seconds'] if context else None,
                      passage=context['passage'] if context else None, blocked=blocked,
                      **editing_scope, goal=goal, text=text.strip(),
                      style_candidate=bool((editing_scope['domain'] or region) and not blocked))
        if region:
            record.update(region=region, region_origin=origin)
        return save_item(ws, 'element_annotations', record)


def save_item(ws, key, item):
    records = ws.data.setdefault(key, {})
    previous = records.get(item['id'])
    records[item['id']] = item
    try:
        ws.save()
    except Exception:
        if previous is None:
            records.pop(item['id'], None)
        else:
            records[item['id']] = previous
        raise
    return item


def bound(data, request, context, decision=None):
    note = data.get('element_annotations', {}).get(request.get('annotation'))
    if not note:
        raise ValueError('Open a saved annotation.')
    if note.get('applied'):
        raise Conflict('This annotation already created a revision.')
    if note['blocked']:
        raise ValueError(note['blocked'])
    if any(note[key] != context[key] for key in ('export', 'sha256', 'revision', 'profile', 'passage')):
        raise Conflict('The annotation belongs to a different cut or passage.')
    at = request.get('at')
    if (type(at) not in (int, float) or not math.isfinite(at)
            or note['frame'] != math.floor(at * FPS + 1e-7)
            or note['frame'] != context['master_frame']):
        raise Conflict('The annotation is pinned to a different frame.')
    if decision:
        if decision['action'] not in ELEMENT_ACTIONS[note['kind']]:
            raise ValueError('The proposed action targets a different element.')
        if decision['action'] == 'region_emphasis' and not note.get('region'):
            raise ValueError('Draw a region to apply a graphic effect.')
        if note['kind'] == 'caption' and decision.get('cue') != note['cue']:
            raise ValueError('The proposal must edit the pinned caption.')
    return note


def approve(ws, request):
    with ws.lock:
        note = ws.data.get('element_annotations', {}).get(request.get('annotation'))
        if not note or not note.get('applied'):
            raise ValueError('Choose an applied annotation.')
        domain = note['domain'] or request.get('domain')
        if not isinstance(domain, str) or domain not in DOMAINS:
            raise ValueError('Choose an editing domain for reuse.')
        if request.get('reviewed') is not True or request.get('rag') is not True:
            raise ValueError('Confirm the rendered result and style reuse.')
        if type(request.get('training', False)) is not bool:
            raise ValueError('Specify whether model training is permitted.')
        if ws.evaluation_access.active:
            raise PermissionError('Evaluation workspaces cannot add production style examples.')
        after = ws.export(request['after'])
        parent = ws.export(note['export'])
        applied = note['applied']
        if (after['job'], after['revision'], after.get('output_profile', '9:16')) != (
            note['job'], applied['revision'], note['profile']
        ) or after['id'] == parent['id'] or after['sha256'] != request.get('sha256'):
            raise Conflict('Open the exact render produced by this annotation.')
        if after['verdict'] not in ('NEEDS_REVIEW', 'READY'):
            raise ValueError('Resolve the render QC issue before saving a style example.')
        for entry in (parent, after):
            if media.sha(Path(entry['folder']) / 'edit.mp4') != entry['sha256']:
                raise Conflict('The rendered evidence changed.')
        asset = ws.data['assets'][note['job']]
        source_hash = asset.get('source_sha256')
        if not isinstance(source_hash, str) or not re.fullmatch(r'[0-9a-f]{64}', source_hash):
            raise ValueError('Reimport the original source so the style example has a source checksum.')
        action = applied['action']
        sample = dict(id=note['id'], schema=VERSION, partition='train',
                      creator=note.get('creator', DEFAULT_CREATOR), domain=domain, topic=note['topic'], element=note['kind'],
                      profile=note['profile'], action=action, treatment=TREATMENTS[action], goal=note['goal'],
                      family=ws.data['jobs'][note['job']].get('source_family', note['job']),
                      source_sha256=source_hash, before=parent['sha256'], after=after['sha256'],
                      status='APPROVED', rag=True, training=request.get('training', False))
        if action == 'region_emphasis':
            sample['palette'] = applied['palette']
        previous = ws.data.get('style_examples', {}).get(sample['id'])
        if previous and {'creator': DEFAULT_CREATOR, **previous} != sample:
            raise Conflict('This style example already has recorded permissions.')
        save_item(ws, 'style_examples', sample)
        return {'id': sample['id'], 'domain': sample['domain'], 'training': sample['training']}


def approved(row, purpose, held_families=(), held_hashes=()):
    return (
        row.get('schema') == VERSION and row.get('partition') == 'train'
        and row.get('status') == 'APPROVED' and row.get(purpose) is True
        and row.get('domain') in DOMAINS and row.get('goal') in GOALS and row.get('profile') in ('9:16', '16:9')
        and row.get('family') and row['family'] not in held_families
        and row.get('source_sha256') and row['source_sha256'] not in held_hashes
        and row.get('action') in ELEMENT_ACTIONS.get(row.get('element'), ())
        and row.get('treatment') == TREATMENTS.get(row.get('action'))
    )


def recipe_rows(rows, domain, topic, element, profile, family, source_hash, goal, creator):
    if not domain:
        return []
    candidates = [
        row for row in rows
        if approved(row, 'rag', (family,), (source_hash,))
        and row.get('creator', DEFAULT_CREATOR) == creator
        and row['domain'] == domain and row['element'] == element
        and row['profile'] == profile and row['goal'] == goal and row['topic'] in (topic, '')
    ]
    candidates.sort(key=lambda row: (row['topic'] != topic, row['id']))
    return candidates


def retrieve(rows, domain, topic, element, profile, family, source_hash, goal, limit=3,
             *, creator=DEFAULT_CREATOR):
    recipes = {}
    for row in recipe_rows(rows, domain, topic, element, profile, family, source_hash, goal, creator):
        recipe = {'action': row['action'], 'treatment': row['treatment']}
        if row.get('palette') in playhead.REGION_COLORS:
            recipe['palette'] = row['palette']
        recipes.setdefault((row['treatment'], recipe.get('palette')), recipe)
    return list(recipes.values())[:limit]


def prefers_presenter(data, editing_scope, profiles, family, source_hash):
    """Apply one bounded choice to optional explain shots shared by all requested profiles."""
    if not editing_scope['domain']:
        return []
    selected = []
    for profile in profiles:
        candidates = recipe_rows(data.get('style_examples', {}).values(), editing_scope['domain'],
                                 editing_scope['topic'], 'broll', profile, family, source_hash, 'pace',
                                 editing_scope['creator'])
        if editing_scope['topic'] and any(row['topic'] == editing_scope['topic'] for row in candidates):
            candidates = [row for row in candidates if row['topic'] == editing_scope['topic']]
        if {row['action'] for row in candidates} != {'presenter'}:
            return []
        selected.extend(row['id'] for row in candidates[:3])
    return list(dict.fromkeys(selected))


def for_target(data, context):
    editing_scope = for_job(data, data['jobs'][context['job']])
    domain, topic = editing_scope['domain'], editing_scope['topic']
    if not domain:
        return {}
    job = data['jobs'][context['job']]
    examples = {}
    for element, goal in [('caption', 'readability'), ('broll', 'pace')]:
        examples[element] = retrieve(data.get('style_examples', {}).values(), domain, topic, element,
                                     context['profile'], job.get('source_family', job['id']),
                                     data['assets'][job['id']].get('source_sha256'), goal,
                                     creator=editing_scope['creator'])
    return {'domain': domain, 'topic': topic, 'guide': DOMAIN_GUIDES[domain], 'examples': examples}


def pending_prompt(ws, context, instruction, decision):
    """Create a learning candidate inside the scoped edit transaction."""
    editing_scope = for_job(ws.data, ws.data['jobs'][context['job']])
    if not editing_scope['domain'] or ws.evaluation_access.active:
        return None
    if not isinstance(instruction, str) or not instruction.strip() or len(instruction) > 2000:
        raise ValueError('Enter an editing request of up to 2000 characters.')
    caption = decision['action'] == 'caption'
    item = {key: context[key] for key in ('job', 'export', 'sha256', 'revision', 'profile',
                                         'passage', 'source_seconds')}
    item.update(editing_scope, id=uuid4().hex, schema=VERSION, at=context['master_seconds'],
                frame=context['master_frame'], kind='caption' if caption else 'broll',
                cue=decision['cue'] if caption else None, goal='readability' if caption else 'pace',
                blocked='', style_candidate=True, text=instruction.strip(), origin='playhead_prompt')
    return save_item(ws, 'element_annotations', item)


def for_note(data, note):
    domain = note['domain']
    if not domain:
        return {}
    job = data['jobs'][note['job']]
    asset = data['assets'][note['job']]
    return {
        'domain': domain, 'topic': note['topic'], 'guide': DOMAIN_GUIDES[domain],
        'examples': retrieve(data.get('style_examples', {}).values(), domain, note['topic'],
                             note['kind'], note['profile'], job.get('source_family', job['id']),
                             asset.get('source_sha256'), note['goal'], creator=note.get('creator', DEFAULT_CREATOR)),
    }


def dataset(rows, held_families=(), held_hashes=(), *, use='training', creator=DEFAULT_CREATOR, domain='', topic=''):
    """Frozen structured policy examples. Private notes and export IDs stay local."""
    items, lineage = [], []
    for row in sorted(rows, key=lambda item: item['id']):
        if (row.get('creator', DEFAULT_CREATOR) != creator or (domain and row.get('domain') != domain)
                or (topic and row.get('topic') != topic) or not approved(row, use, held_families, held_hashes)):
            continue
        features = {key: row[key] for key in ('domain', 'topic', 'element', 'profile', 'goal')}
        target = {key: row[key] for key in ('action', 'treatment')}
        if row.get('palette') in playhead.REGION_COLORS:
            target['palette'] = row['palette']
        items.append({'input': features, 'target': target})
        lineage.append({key: row[key] for key in ('id', 'family', 'source_sha256', 'before', 'after')})
    return {'schema': VERSION, 'use': use, 'total': len(items),
            'sha256': digest(items), 'rows': items, 'lineage': lineage}

