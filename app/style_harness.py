
"""Development harness and gated export for domain/topic editing-style policies."""
import argparse
from contextlib import nullcontext
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import playhead_cli
from revisions import digest
from style_annotations import ELEMENT_ACTIONS, TREATMENTS, approve, bound, dataset, prefers_presenter, retrieve
from style_catalog import DEFAULT_CREATOR, DOMAINS, DOMAIN_GUIDES, preset, scope

CASES = (
    ('finance', 'lạm phát', 'caption', 'readability', 'Tỷ lệ 5 phàn trăm.', 'Tỷ lệ 5 phần trăm.'),
    ('real_estate', 'bàn giao', 'caption', 'readability', 'Diện tich 70 m².', 'Diện tích 70 m².'),
    ('ai_tutorial', 'lưu thay đổi', 'broll', 'source_grounding', '', ''),
    ('insurance', 'loại trừ', 'caption', 'readability', 'Điều khoản loại trư.', 'Điều khoản loại trừ.'),
    ('logistics', 'giao nhận', 'broll', 'pace', '', ''),
    ('knowledge', 'xác suất', 'caption', 'clarity', 'Xác suât có điều kiện.', 'Xác suất có điều kiện.'),
    ('personal_growth', 'thói quen', 'broll', 'pace', '', ''),
)


def fixture(case):
    domain, topic, element, goal, before, after = case
    action = 'caption' if before else ('broll' if domain == 'ai_tutorial' else 'presenter')
    note = dict(id='pin', kind=element, frame=360, cue=4, blocked='', domain=domain,
                topic=topic, goal=goal, export='dev-export', sha256='a' * 64, revision=4,
                profile='9:16', passage='passage', at=12.0)
    context = dict(export=note['export'], sha256=note['sha256'], revision=4, profile='9:16',
                   passage='passage', master_frame=360, master_seconds=12, source_seconds=20,
                   quote=before or 'Ví dụ minh họa bằng lời.', project_editing_tags=[domain],
                   cues=[dict(index=4, text=before), dict(index=9, text=before)] if before else [],
                   assigned_broll=[dict(id='illustration', name='generic illustration')] if not before else [],
                   timeline_layers=['illustration or demo'] if not before else [],
                   element=dict(kind=element, pin={'x': .4, 'y': .72}, caption_index=4 if before else None,
                                allowed_actions=ELEMENT_ACTIONS[element], goal=goal))
    expected = dict(action=action, cue=4 if before else -1, text=after,
                    asset='illustration' if action == 'broll' else '', reason='')
    instruction = ('Sửa đúng lỗi chính tả thành câu: ' + after if before else
                   'Chỉ thay cảnh minh họa được đánh dấu bằng clip illustration, giữ nguyên lời.' if action == 'broll'
                   else 'Bỏ cảnh chèn ở đoạn này để quay về cảnh người nói.')
    return note, context, expected, instruction


def candidate(note, expected):
    action = expected['action']
    return dict(id='exact', schema=1, partition='train', status='APPROVED', rag=True, training=True,
                domain=note['domain'], topic=note['topic'], goal=note['goal'], element=note['kind'],
                profile='9:16', action=action, treatment=TREATMENTS[action],
                family='different-family', source_sha256='b' * 64, before='c' * 64, after='d' * 64)


def rejects(call):
    try:
        call()
    except ValueError:
        return True
    return False


def evaluate(args):
    runner = None
    if args.codex:
        runner = shutil.which('codex.exe' if sys.platform == 'win32' else 'codex')
        if runner is None:
            raise ValueError('Install Codex CLI before running the model harness.')
    records = []
    scratch = (tempfile.TemporaryDirectory(prefix='thc-style-eval-', dir=args.out.parent if args.out else None)
               if runner else nullcontext())
    with scratch as directory:
        if runner:
            root = Path(directory)
            (root / 'work').mkdir()
        for case in CASES:
            if args.domain and case[0] != args.domain:
                continue
            note, context, expected, instruction = fixture(case)
            example = candidate(note, expected)
            variants = [example, {**example, 'id': 'other-topic', 'topic': 'khác'},
                        {**example, 'id': 'same-family', 'family': 'current-family'},
                        {**example, 'id': 'same-media', 'source_sha256': 'a' * 64},
                        {**example, 'id': 'vertical-only', 'profile': '16:9'},
                        {**example, 'id': 'hidden', 'partition': 'sealed'},
                        {**example, 'id': 'other-domain', 'domain': 'finance' if note['domain'] != 'finance' else 'knowledge'},
                        {**example, 'id': 'other-creator', 'creator': 'another-creator'},
                        {**example, 'id': 'rag-only', 'training': False},
                        {**example, 'id': 'unapproved', 'status': 'NOTE'}]
            query = (note['domain'], note['topic'], note['kind'], note['profile'],
                     'current-family', 'a' * 64, note['goal'])
            expected_recipe = dict(action=example['action'], treatment=example['treatment'])
            irrelevant = [row for row in variants if row['id'] not in ('exact', 'rag-only')]
            train = dataset(variants, ['current-family'], ['a' * 64])
            state = {'element_annotations': {'pin': note}}
            request = {'annotation': 'pin', 'at': 12.0}
            contract = {
                'eligible_recipe': retrieve(variants, *query) == [expected_recipe],
                'supported_builtin_preset': preset(note['domain'], DEFAULT_CREATOR)['preset_origin'] == 'curated_rules',
                'isolated_creator_export': all(r['id'] != 'other-creator' for r in train['lineage']),
                'scoped_retrieval': not retrieve(irrelevant, *query),
                'training_consent': 'rag-only' not in {r['id'] for r in train['lineage']},
                'held_out_isolation': {'hidden', 'same-media', 'same-family'}.isdisjoint(
                    {r['id'] for r in train['lineage']}),
                'rejects_other_frame': rejects(lambda: bound(state, {**request, 'at': 13}, context, expected)),
                'rejects_other_element': rejects(lambda: bound(state, request, context, {**expected, 'action': 'logo'})),
            }
            if note['kind'] == 'caption':
                contract['rejects_other_caption'] = rejects(
                    lambda: bound(state, request, context, {**expected, 'cue': 9}))
            if note['kind'] == 'broll' and note['goal'] == 'pace':
                local = scope(DEFAULT_CREATOR, note['domain'], note['topic'])
                mock = lambda rows: {'style_examples': {row['id']: row for row in rows}}
                def policy(rows, profiles=('9:16',), editing_scope=local):
                    return prefers_presenter(mock(rows), editing_scope, profiles, 'current-family', 'a' * 64)
                contract['native_presenter_policy'] = policy([example]) == ['exact']
                contract['both_ratios_require_evidence'] = not policy([example], ('9:16', '16:9'))
                contract['other_creator_policy_excluded'] = not policy([example], editing_scope={**local, 'creator': 'other'})
                conflicting = {**example, 'action': 'broll', 'treatment': TREATMENTS['broll'], 'id': 'conflict'}
                contract['conflicting_preferences_use_default'] = not policy([example, conflicting])
            trials = {}
            if runner:
                for name, examples in (('baseline', []), ('with_style_memory', [expected_recipe])):
                    context['style_context'] = dict(domain=note['domain'], topic=note['topic'],
                                                    guide=DOMAIN_GUIDES[note['domain']], examples=examples)
                    prompt = playhead_cli.build_prompt(context, instruction)
                    decision = playhead_cli.plan_with_codex(runner, root, prompt, sys.platform == 'win32')
                    trials[name] = {'prompt_sha256': digest(prompt),
                                    'exact': all(decision[k] == expected[k]
                                                 for k in ('action', 'text', 'cue', 'asset'))}
            records.append(dict(domain=note['domain'], topic=note['topic'], contract=contract, model=trials))
    return dict(schema=1, scope='public_synthetic_development', fixture_sha256=digest(CASES),
                planner_sha256=digest(Path(playhead_cli.__file__).read_text(encoding='utf8')),
                grader_sha256=digest(Path(__file__).read_text(encoding='utf8')),
                compares=['static_style_guide', 'same_guide_plus_approved_recipes'] if runner else [],
                repetitions=1 if runner else 0,
                rows=records, passed=all(all(row['contract'].values())
                                         and all(run['exact'] for run in row['model'].values()) for row in records),
                release_authorized=False)


def export(args):
    state = json.loads((args.workspace / 'workspace.json').read_text(encoding='utf-8'))
    holdout = json.loads(args.holdout.read_text(encoding='utf-8'))
    def identifiers(key):
        items = holdout.get(key)
        if not isinstance(items, list) or any(not isinstance(item, str) or not item.strip() for item in items):
            raise ValueError('Declare both family and source hash lists in the holdout manifest.')
        return items
    families, hashes = identifiers('families'), identifiers('source_sha256')
    if any(not re.fullmatch(r'[a-f0-9]{64}', h) for h in hashes):
        raise ValueError('Invalid source checksum in the holdout manifest.')
    if (args.workspace / 'evaluation-access.json').is_file():
        raise PermissionError('Evaluation workspaces cannot export production style examples.')
    selected = scope(args.creator, args.domain or '', args.topic or '')
    report = dataset(state.get('style_examples', {}).values(), families, hashes, use=args.use, **selected)
    report['editing_scope'] = selected
    report['holdout_sha256'] = digest(holdout)
    return report


def status(args):
    state = json.loads((args.workspace / 'workspace.json').read_text(encoding='utf-8'))
    selected = scope(args.creator, args.domain or '', args.topic or '')
    queue = {domain: {'awaiting_render_review': 0, 'rag_only': 0, 'training_approved': 0} for domain in (*DOMAINS, 'unclassified')}
    pending = []
    examples = state.get('style_examples', {})
    for note in state.get('element_annotations', {}).values():
        if not note.get('style_candidate'):
            continue
        example = examples.get(note['id'])
        row = example or note
        domain = row.get('domain') or 'unclassified'
        if (row.get('creator', DEFAULT_CREATOR) != selected['creator']
                or (selected['domain'] and domain != selected['domain'])
                or (selected['topic'] and row.get('topic') != selected['topic'])):
            continue
        if example:
            queue[domain]['training_approved' if example.get('training') else 'rag_only'] += 1
            continue
        queue[domain]['awaiting_render_review'] += 1
        item = dict(id=note['id'], domain=note['domain'], topic=note['topic'], profile=note['profile'],
                    state='AWAITING_EDIT')
        if applied := note.get('applied'):
            item['state'] = 'AWAITING_RENDER'
            match = next((output for output in reversed(state.get('exports', []))
                          if output['job'] == note['job'] and output['revision'] == applied['revision']
                          and output.get('output_profile', '9:16') == note['profile']
                          and output['verdict'] in ('NEEDS_REVIEW', 'READY')), None)
            if match:
                item.update(state='AWAITING_RENDER_REVIEW', after=match['id'], sha256=match['sha256'])
        pending.append(item)
    return {'schema': 1, 'editing_scope': selected, 'domains': queue, 'pending': pending}


def approve_render(args):
    from workspace_session import BusyWorkspace, Session, remote

    request = dict(annotation=args.annotation, after=args.after, sha256=args.sha256,
                   reviewed=args.reviewed, rag=True, training=args.training, domain=args.domain)
    try:
        with Session(args.workspace) as ws:
            return approve(ws, request)
    except BusyWorkspace:
        return remote(args.workspace, 'style-approve', request)


def catalog(_args):
    return {'domains': [{'id': key, **preset(key, DEFAULT_CREATOR), 'guide': DOMAIN_GUIDES[key]}
                        for key in DOMAINS]}


def run(argv):
    if argv and argv[0] == 'nct-scene':
        import nct_scene
        return nct_scene.main(argv[1:])
    if argv and argv[0] == 'extract':
        import reverse_extract
        return reverse_extract.run(argv[1:])
    if argv and argv[0] in ('reverse', 'inspect', 'build', 'render-component', 'apply', 'transfer-eval'):
        import reverse_edit
        return reverse_edit.run(argv)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    evaluate_parser = sub.add_parser('eval', help='Run the public synthetic development harness')
    evaluate_parser.add_argument('--domain', choices=DOMAINS)
    evaluate_parser.add_argument('--codex', action='store_true')
    evaluate_parser.add_argument('--out', type=Path)
    export_parser = sub.add_parser('export', help='Export approved structured examples with holdout filtering')
    export_parser.add_argument('--workspace', type=Path, required=True)
    export_parser.add_argument('--holdout', type=Path, required=True)
    export_parser.add_argument('--out', type=Path, required=True)
    export_parser.add_argument('--use', choices=('training', 'rag'), default='training')
    status_parser = sub.add_parser('status', help='Count reviewed and waiting style examples by domain')
    status_parser.add_argument('--workspace', type=Path, required=True)
    for selection in (export_parser, status_parser):
        selection.add_argument('--creator', default=DEFAULT_CREATOR)
        selection.add_argument('--domain', choices=DOMAINS)
        selection.add_argument('--topic')
    approved_parser = sub.add_parser('approve', help='Approve the exact reviewed result for local RAG')
    approved_parser.add_argument('--workspace', type=Path, required=True)
    approved_parser.add_argument('--annotation', required=True)
    approved_parser.add_argument('--after', required=True)
    approved_parser.add_argument('--sha256', required=True)
    approved_parser.add_argument('--domain', choices=DOMAINS)
    approved_parser.add_argument('--reviewed', action='store_true', required=True)
    approved_parser.add_argument('--training', action='store_true')
    sub.add_parser('catalog', help='List the built-in domain presets')
    import style_policy_model
    style_policy_model.register(sub)
    args = parser.parse_args(argv)
    try:
        report = {'eval': evaluate, 'export': export, 'status': status,
                  'approve': approve_render, 'catalog': catalog,
                  'fit': style_policy_model.cli_fit, 'predict': style_policy_model.cli_predict}[args.command](args)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(3, f'THC style: {error}\n')
    result = json.dumps(report, ensure_ascii=False, indent=2)
    if getattr(args, 'out', None):
        with args.out.open('x', encoding='utf-8') as f:
            f.write(result + '\n')
        print(args.out)
    else:
        print(result)
    return 0 if report.get('passed', True) else 1

