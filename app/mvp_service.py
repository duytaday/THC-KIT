"""Workspace-pinned render submission and status for the Windows MVP pilot."""
import copy
from pathlib import Path
import re
import uuid

import entitlements
import creator_editor
from engine import media
from revisions import Conflict, digest

ID=re.compile(r'[a-f0-9]{32}')
REQUEST=re.compile(r'[a-zA-Z0-9_-]{8,96}')


def display(ws, record):
    if 'outcome' in record:
        return dict(record['outcome'])
    job=ws.data['jobs'][record['recording']]
    exports=[dict(id=e['id'],sha256=e['sha256'],profile=e.get('output_profile','9:16'),
                  revision=e['revision'],qc=e['verdict'])
             for e in ws.data['exports'] if e.get('pilot_job_id')==record['job_id']]
    current = job.get('pilot_job_id') == record['job_id']
    done={e['profile'] for e in exports} == set(record['profiles'])
    if current and job['status'] == 'Failed':
        done = False
    state='COMPLETED' if done else job['status'] if job.get('pilot_job_id')==record['job_id'] else 'SUPERSEDED'
    return {**{k:record[k] for k in ('job_id','request_id','recording','revision','profiles')},
            'status':state,'outputs':exports,
            **{k:record[k] for k in ('source_export','source_sha256','source_revision','source_frame','scene','source_seconds','contract','layer','region','preview_sha256','artifacts') if k in record},
            'attempt': job.get('pilot_attempt', 0) if current else None,
            'stage': job.get('stage') if current else None,
            'pickup_count':len(job.get('auto_requirements',[])) if job['revision']==record['revision'] else None}


def owned_job(ws,recording):
    if not isinstance(recording,str) or not ID.fullmatch(recording) or recording not in ws.data['jobs']:
        raise ValueError('Choose a recording ID in this workspace.')
    job=ws.data['jobs'][recording]
    if job.get('archived'):
        raise ValueError('Restore the recording before starting a render.')
    return job


def attach_render(job, receipt):
    artifacts = {profile: uuid.uuid4().hex for profile in receipt['profiles']}
    receipt['artifacts'] = artifacts
    job.update(pilot_job_id=receipt['job_id'], pilot_job_revision=receipt['revision'],
               pilot_artifacts=artifacts, pilot_attempt=0)


def submit(ws, body):
    if set(body)!={'recording','revision','profile','request_id'}:
        raise ValueError('Supply recording, revision, profile and request_id.')
    request=body['request_id']
    if not isinstance(request,str) or not REQUEST.fullmatch(request):
        raise ValueError('Supply a stable request_id with 8–96 letters, digits, hyphens or underscores.')
    if type(body['revision']) is not int or body['revision'] < 0:
        raise ValueError('Supply the expected project revision.')
    if body['profile'] not in ('9:16','16:9','both'):
        raise ValueError('Choose 9:16, 16:9 or both.')
    with ws.lock:
        job=owned_job(ws,body['recording'])
        slot=digest(['render',job['id'],request])
        fingerprint=digest(body)
        saved=ws.data.get('pilot_requests',{}).get(slot)
        if saved:
            if saved['fingerprint'] != fingerprint:
                raise Conflict('Request ID already has a different payload.')
            return {**display(ws,saved), 'replayed':True}
        entitlements.require(ws.root)
        if ws.auto_run_lock.locked() or job['revision']!=body['revision'] or job['status'] in ('Queued','Rendering'):
            raise Conflict('Recording changed or is already rendering. Refresh Outputs.')
        before, deferred=copy.deepcopy(ws.data),getattr(ws,'_save_deferred',False)
        ws._save_deferred=True
        try:
            profiles=media.output_profiles(body['profile'])
            queued=ws.queue([job['id']],profiles=profiles,remember_profiles=False,start=False)
            if queued['queued']!=1:
                raise ValueError(job['stage'])
            record=dict(job_id=uuid.uuid4().hex,request_id=request,recording=job['id'],revision=job['revision'],
                        profiles=profiles,fingerprint=fingerprint)
            attach_render(job, record)
            ws.data.setdefault('pilot_requests',{})[slot]=record
            ws._save_deferred=deferred
            ws.save()
        except BaseException:
            ws.data=before
            ws._save_deferred=deferred
            raise
        ws.pool.submit(ws.run,job['id'])
        return {**display(ws,record),'replayed':False}


def scene_command(ws, body, *, preview=False, legacy=False):
    import playhead
    import style_annotations

    required = {'recording', 'export', 'sha256', 'frame', 'decision'}
    if not preview:
        required.add('request_id')
    optional = {'annotation', 'style_instruction'}
    if not preview and not legacy:
        optional.add('preview_sha256')
    if not isinstance(body, dict) or not required <= body.keys() or body.keys() - required - optional:
        raise ValueError('Supply the exact export, frame and one typed scene edit.')
    request_id = body.get('request_id')
    expected_preview = body.get('preview_sha256')
    if 'preview_sha256' in body and (not isinstance(expected_preview, str)
                                    or not re.fullmatch(r'[0-9a-f]{64}', expected_preview)):
        raise ValueError('Use the preview_sha256 returned by scene-preview.')
    if (not preview and (not isinstance(request_id, str) or not REQUEST.fullmatch(request_id))
            or type(body['frame']) is not int or body['frame'] < 0
            or not isinstance(body['export'], str) or not ID.fullmatch(body['export'])
            or not isinstance(body['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', body['sha256'])):
        raise ValueError('Invalid scene edit identity.')
    annotation = body.get('annotation') or None
    style = body.get('style_instruction') or ''
    if (annotation is not None and (not isinstance(annotation, str) or not ID.fullmatch(annotation))
            or not isinstance(style, str) or len(style) > 2000):
        raise ValueError('Invalid annotation or editing instruction.')
    decision = body['decision']
    if not isinstance(decision, dict):
        raise ValueError('Select one supported scene edit.')
    action = decision.get('action')
    fields = {'caption': {'cue', 'text'}, 'broll': {'asset'},
              'presenter': set(), 'region_emphasis': {'text'}}
    if not isinstance(action, str) or action not in fields or set(decision) != fields[action] | {'action'}:
        raise ValueError('Select one supported scene edit with the matching fields.')
    decision = dict(decision)
    if action == 'caption' and (not isinstance(decision['text'], str)
            or not 1 <= len(decision['text'].strip()) <= 400):
        raise ValueError('Enter the complete replacement caption.')
    if action == 'caption':
        decision['text'] = decision['text'].strip()

    with ws.lock:
        job = owned_job(ws, body['recording'])
        slot = digest(['caption' if legacy else 'scene.v1', job['id'], request_id])
        intent = digest([job['id'], body['export'], body['sha256'], body['frame'], annotation, decision])
        fingerprint = digest({**body, 'decision': decision, 'annotation': annotation, 'style_instruction': style.strip()})
        if legacy:
            fingerprint = digest({k: body[k] for k in ('recording', 'export', 'sha256', 'frame', 'request_id')}
                                 | {'text': body['decision']['text']})
        requests = ws.data.get('pilot_requests', {})
        prior = requests.get(slot) if not preview else None
        if prior:
            if prior['fingerprint'] != fingerprint:
                raise Conflict('Request ID already has a different payload.')
            return {**display(ws, prior), 'replayed': True}
        if not preview and not legacy:
            prior = next((r for r in requests.values() if r.get('intent_digest') == intent), None)
            if prior:
                if expected_preview is not None and prior.get('preview_sha256') != expected_preview:
                    raise Conflict('The preview does not match this scene edit. Preview it again.')
                requests[slot] = {**prior, 'fingerprint': fingerprint}
                try:
                    ws.save()
                except BaseException:
                    del requests[slot]
                    raise
                return {**display(ws, prior), 'replayed': True}
        if not preview:
            entitlements.require(ws.root)
        at = body['frame'] / playhead.FPS
        exported = ws.export(body['export'])
        if not exported or exported['job'] != job['id']:
            raise ValueError('Choose an export in the pinned recording.')
        ctx = playhead.target(ws.data, body['export'], body['sha256'], at)
        if media.sha(Path(exported['folder']) / 'edit.mp4') != ctx['sha256']:
            raise Conflict('The MP4 bytes changed. Reopen the exact export in Outputs.')
        if legacy:
            if len(ctx['cues']) != 1:
                raise ValueError('Choose a single visible cue on the pinned recording.')
            decision['cue'] = ctx['cues'][0]['index']
        command = dict(export=ctx['export'], sha256=ctx['sha256'], at=at, decision=decision,
                       annotation=annotation, style_instruction=style.strip())
        note = style_annotations.bound(ws.data, command, ctx, decision) if annotation else None
        if action == 'region_emphasis':
            playhead.graphic_changes(ws, ctx, note, decision)
        else:
            edit = playhead.edit_body(ctx, decision)
            if preview:
                if action == 'caption':
                    creator_editor.caption(ws, edit, prepare=True)
                else:
                    creator_editor.shot(ws, edit, prepare=True)
        target = dict(contract='thc.scene.v1', source_export=ctx['export'],
                      source_sha256=ctx['sha256'], source_revision=ctx['revision'],
                      source_frame=ctx['master_frame'], scene=ctx['passage'],
                      source_seconds=ctx['source_seconds'], layer=action,
                      region=note.get('region') if note else None)
        if not legacy:
            asset_sha256 = None
            if action == 'broll':
                asset = ws.data['assets'][decision['asset']]
                ws.evaluation_access.asset(asset)
                try:
                    asset_sha256 = media.sha(asset['path'])
                except OSError as error:
                    raise Conflict('The selected B-roll file is unavailable. Relink it and preview again.') from error
            preview_sha256 = digest({
                'contract': 'thc.scene.preview.v1', 'recording': job['id'],
                'target': target, 'profile': ctx['profile'], 'patch': decision,
                'style_instruction': style.strip(), 'annotation': annotation,
                'visible_cues': ctx['cues'] if action == 'caption' else [],
                'graphic_window_end': ctx['graphic_window_end'] if action == 'region_emphasis' else None,
                'asset_sha256': asset_sha256,
            })
            if expected_preview is not None and expected_preview != preview_sha256:
                raise Conflict('The preview does not match this scene edit. Preview it again.')
            target['preview_sha256'] = preview_sha256
        if preview:
            return {**target, 'profile': ctx['profile'], 'patch': decision}
        record = dict(job_id=uuid.uuid4().hex, request_id=request_id, recording=job['id'],
                      profiles=[ctx['profile']], fingerprint=fingerprint, **target)
        if not legacy:
            record['intent_digest'] = intent

        def save_job(result, _context):
            record['revision'] = result['revision']
            attach_render(ws.data['jobs'][job['id']], record)
            ws.data.setdefault('pilot_requests', {})[slot] = record

        outcome = playhead.apply(ws, command, record_job=save_job)
        if not outcome['changed']:
            result = {**target, 'status': 'UNCHANGED', 'revision': outcome['revision']}
            record.update(job_id=None, revision=outcome['revision'], outcome=result)
            ledger = ws.data.setdefault('pilot_requests', {})
            ledger[slot] = record
            try:
                ws.save()
            except BaseException:
                del ledger[slot]
                raise
            return {**result, 'replayed': False}
        return {**display(ws, record), 'replayed': False}


def edit(ws, body):
    if set(body) != {'recording', 'export', 'sha256', 'frame', 'text', 'request_id'}:
        raise ValueError('Supply recording, export, SHA-256, frame, text and request_id.')
    return scene_command(ws, {k: v for k, v in body.items() if k != 'text'}
                         | {'decision': {'action': 'caption', 'cue': -1, 'text': body['text']}}, legacy=True)


def dispatch(ws,action,body):
    if action=='license':
        return entitlements.status(ws.root)
    if action=='activate':
        with ws.lock:
            return entitlements.activate(ws.root,body)
    if action=='submit':
        return submit(ws,body)
    if action=='edit':
        return edit(ws,body)
    if action in ('scene-preview', 'scene-apply'):
        return scene_command(ws, body, preview=action == 'scene-preview')
    if action=='describe':
        job=owned_job(ws,body['recording'])
        return dict(recording=job['id'],revision=job['revision'],status=job['status'],
                    has_timed_script=bool(job['settings']['script']),license=entitlements.status(ws.root))
    if action=='status':
        with ws.lock:
            record=next((v for v in ws.data.get('pilot_requests',{}).values()
                         if v['job_id']==body['job'] and v['recording']==body['recording']),None)
            if record is None:
                raise ValueError('Unknown job for this recording.')
            return display(ws,record)
    raise ValueError('Unsupported pilot action.')
