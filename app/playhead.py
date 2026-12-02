"""Resolve an exact exported frame and apply one bounded passage edit."""

import copy
import json
import math
from pathlib import Path

import creator_editor
from project_media import broll_available
from engine.edit import FPS
from revisions import Conflict, digest


REGION_COLORS = {'amber': 'FFD98D', 'cyan': '63E8DB', 'white': 'FFFFFF'}


def anchor(data, export_id, sha256, at):
    entry = next((item for item in data['exports'] if item['id'] == export_id), None)
    if not entry or entry['sha256'] != sha256:
        raise Conflict('Reopen the exact export in Outputs.')
    job_id = entry['job']
    job = data['jobs'][job_id]
    profile = entry.get('output_profile', '9:16')
    latest = next(item for item in reversed(data['exports'])
                  if item['job'] == job_id and item.get('output_profile', '9:16') == profile)
    if latest['id'] != export_id or job['revision'] != entry['revision']:
        raise Conflict('There is a newer cut or revision. Open it in Outputs.')
    if job.get('archived') or job['status'] in ('Queued', 'Rendering'):
        raise Conflict('This recording is archived or rendering.')
    if type(at) not in (int, float) or not math.isfinite(at) or not 0 <= at < entry['duration']:
        raise ValueError('Choose a time inside the exported MP4.')
    frame = math.floor(at * FPS + 1e-7)
    return entry, job, profile, frame


def target(data, export_id, sha256, at):
    entry, job, profile, frame = anchor(data, export_id, sha256, at)
    job_id = entry['job']
    report = json.loads((Path(entry['folder']) / 'edit-review.json').read_text(encoding='utf-8'))
    clock = report.get('time_map_source_in_out_master_in')
    if not clock:
        raise ValueError('This export has no verified timeline mapping. Render a new version.')
    source_at = None
    for start, end, offset in clock:
        first = round(offset * FPS)
        if first <= frame < first + round((end - start) * FPS):
            source_at = round(start * FPS + frame - first) / FPS
            break
    if source_at is None:
        raise ValueError('This frame does not map to a retained source segment.')
    view = creator_editor.read_saved(job, entry, data['assets'][job_id]['duration'])
    matches = [beat for beat in view['beats']
               if any(segment['source_start'] <= source_at < segment['source_end']
                      for segment in beat['segments'])]
    if len(matches) != 1:
        raise ValueError('This frame has no single editable passage. Pause on the sentence to edit.')
    beat = matches[0]
    active_cues = [cue for cue in beat['cues'] if cue['start'] <= source_at < cue['end']]
    visible = []
    for cutaway in view['plan'].get('proof', []):
        if cutaway['start'] <= source_at < cutaway['end']:
            visible.append('illustration or demo')
    for motion in view['plan'].get('motion_specs', []):
        if motion['source_start'] <= source_at < motion['source_end']:
            visible.append('motion graphic')
    cover = view['plan'].get('cover')
    if cover and frame < cover['frames']:
        visible.append('opening cover overlay')
    assets = [
        {'id': asset['id'], 'name': asset['name'], 'duration': asset['duration']}
        for asset in data['assets'].values()
        if broll_available(asset, job)
    ]
    transition = min(end for start, end, _ in clock if start <= source_at < end)
    for clip in view['plan'].get('proof', []):
        for edge in (clip['start'], clip['end']):
            if source_at < edge < transition:
                transition = edge
    for motion in view['plan'].get('motion_specs', []):
        for edge in (motion['source_start'], motion['source_end']):
            if source_at < edge < transition:
                transition = edge
    return dict(job=job_id, export=export_id, sha256=sha256, revision=entry['revision'],
                profile=profile, master_seconds=at, master_frame=frame,
                source_seconds=source_at, passage=beat['id'], passage_basis=view['basis'],
                quote=beat['quote'], cues=active_cues, assigned_broll=assets,
                project_editing_tags=data.get('project_tags', {}).get(job.get('collection'), []),
                timeline_layers=visible, graphic_window_end=transition)


def edit_body(context, decision):
    action = decision['action']
    if action in ('broll', 'presenter') and any(layer in context['timeline_layers'] for layer in ('opening cover overlay', 'motion graphic')):
        raise ValueError('This frame has a cover or motion graphic. Open its dedicated editor.')
    body = dict(id=context['job'], export=context['export'], sha256=context['sha256'],
                revision=context['revision'], beat=context['passage'])
    if action == 'caption':
        if type(decision.get('cue')) is not int or decision['cue'] not in {c['index'] for c in context['cues']}:
            raise ValueError('The correction must target a caption visible at the paused frame.')
        body['cues'] = [dict(index=decision['cue'], text=decision.get('text'))]
    elif action == 'broll':
        if decision.get('asset') not in {a['id'] for a in context['assigned_broll']}:
            raise ValueError('Select B-roll assigned to this recording.')
        body['asset'] = decision['asset']
    elif action == 'presenter':
        body['asset'] = ''
    else:
        raise ValueError('Choose a supported local edit.')
    return body


def graphic_changes(ws, context, note, decision):
    from style_annotations import region_geometry
    if note is None or not note.get('region'):
        raise ValueError('Draw a region to apply a graphic effect.')
    palette = decision.get('text')
    if not isinstance(palette, str) or palette not in REGION_COLORS:
        raise ValueError('Choose an amber, cyan or white outline.')
    if 'opening cover overlay' in context['timeline_layers']:
        raise ValueError('This frame is part of the opening cover.')
    start = context['source_seconds']
    end = min(context['graphic_window_end'], start + 24 / FPS)
    if end - start < .2:
        raise ValueError('Select an earlier frame in this shot for the outline.')
    region = region_geometry(note['region'])
    if region['w'] * region['h'] > .6:
        raise ValueError('Draw a smaller region around the graphic.')
    creator_editor._selection(ws, dict(id=context['job'], export=context['export'],
                                     sha256=context['sha256'], revision=context['revision'],
                                     beat=context['passage']))
    treatment = dict(source_start=start, source_end=end, profile=context['profile'],
                     region=region, palette=palette)
    current = ws.data['jobs'][context['job']]['settings'].get('region_emphasis', [])
    if treatment in current:
        return {'region_emphasis': current}
    if any(item['profile'] == treatment['profile']
           and item['source_start'] < end and item['source_end'] > start for item in current):
        raise ValueError('An outline already plays at this time.')
    return {'region_emphasis': [*current, treatment]}


def apply(ws, request, *, record_job=None):
    with ws.lock:
        if ws.auto_run_lock.locked():
            raise Conflict('Wait for the active batch before editing this passage.')
        from entitlements import require
        require(ws.root)
        context = target(ws.data, request['export'], request['sha256'], request['at'])
        decision = request['decision']
        note = None
        if request.get('annotation'):
            from style_annotations import bound
            note = bound(ws.data, request, context, decision)
        graphic = decision['action'] == 'region_emphasis'
        changes = graphic_changes(ws, context, note, decision) if graphic else None
        body = (dict(id=context['job'], revision=context['revision'], export=context['export'],
                     sha256=context['sha256']) if graphic else edit_body(context, decision))
        job_id = context['job']

        previous = copy.deepcopy(ws.data)
        deferred = getattr(ws, '_save_deferred', False)
        ws._save_deferred = True
        try:
            result = (creator_editor.save_passage(ws, body, changes) if graphic
                      else creator_editor.revise(ws, body))
            if result['changed']:
                creator_editor.mark_export_revision(ws, ws.data['jobs'][job_id], [context['profile']])
                queued = ws.queue([job_id], digest([body, context['profile']]),
                                  profiles=[context['profile']], remember_profiles=False, start=False)
                if queued['queued'] != 1:
                    raise ValueError('The updated cut cannot be queued. The previous revision was kept.')
            if result['changed'] and not note and request.get('style_instruction'):
                from style_annotations import pending_prompt
                note = pending_prompt(ws, context, request['style_instruction'], decision)
            if result['changed'] and note:
                note['applied'] = {'revision': result['revision'], 'action': decision['action']}
                if graphic:
                    note['applied']['palette'] = decision['text']
            if result['changed'] and record_job:
                record_job(result, context)
            ws._save_deferred = deferred
            ws.save()
        except BaseException:
            ws.data = previous
            ws._save_deferred = deferred
            raise
        if result['changed']:
            ws.pool.submit(ws.run, job_id)
        return {**result, 'status': 'Queued' if result['changed'] else result['status'],
                'job': job_id, 'output_profile': context['profile'], 'queued': result['changed'],
                'style_candidate': note['id'] if note and result['changed'] and note['style_candidate'] else None}

