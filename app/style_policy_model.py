"""Opt-in supervised policy for optional talk-to-camera cutaways."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from revisions import digest
from style_annotations import approved, prefers_presenter
from style_catalog import DEFAULT_CREATOR, DOMAINS, scope

SCHEMA = 'thc-style-policy-model/1'
ACTIONS = ('broll', 'presenter')
PROFILES = ('9:16', '16:9')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def ids(manifest, key, *, hashes=False):
    values = manifest.get(key)
    if not isinstance(values, list) or any(
        not isinstance(value, str) or not value.strip()
        or hashes and not re.fullmatch('[0-9a-f]{64}', value)
        for value in values
    ):
        raise ValueError(f'Declare a valid {key} list.')
    return set(values)


def group(rows):
    """Count one consistent decision per independent source family and context."""
    votes = defaultdict(set)
    for row in rows:
        key = (row['profile'], row['topic'], row['family'])
        votes[key].add(row['action'])
    return {key: next(iter(choices)) for key, choices in votes.items() if len(choices) == 1}


def summarize(votes):
    by_context = defaultdict(Counter)
    for (profile, topic, _family), action in votes.items():
        by_context[(profile, topic)][action] += 1
    return [dict(profile=profile, topic=topic, counts={action: counts[action] for action in ACTIONS})
            for (profile, topic), counts in sorted(by_context.items())]


def estimate(contexts, profile, topic):
    match = next((row for row in contexts if (row['profile'], row['topic']) == (profile, topic)), None)
    if not match:
        return {'action': None, 'support': 0, 'score': None}
    counts = match['counts']
    support = sum(counts.values())
    best = max(ACTIONS, key=counts.__getitem__)
    # A uniform beta prior shrinks estimates from small contexts toward 0.5.
    score = (counts[best] + 1) / (support + 2)
    return dict(action=best if support >= 3 and score >= .75 else None,
                support=support, score=round(score, 4))


def evaluate(contexts, train, test, creator, domain):
    correct = Counter()
    selected = 0
    train_pool = {'style_examples': {row['id']: row for row in train}}
    votes = group(test)
    for (profile, topic, family), expected in votes.items():
        predicted = estimate(contexts, profile, topic)['action']
        selected += predicted is not None
        rag = 'presenter' if prefers_presenter(train_pool, scope(creator, domain, topic),
                                               (profile,), family, None) else 'broll'
        for arm, actual in (('rules', 'broll'), ('rag', rag), ('learned_with_rag_fallback', predicted or rag)):
            correct[arm] += actual == expected
    return {'validation_contexts': len(votes), 'prediction_coverage': selected,
            'correct': {arm: correct[arm] for arm in ('rules', 'rag', 'learned_with_rag_fallback')}}


def fit(rows, creator, domain, split):
    selected = scope(creator, domain)
    if not selected['domain']:
        raise ValueError('Choose a domain for the model.')
    validation = ids(split, 'validation_families')
    sealed = ids(split, 'sealed_families')
    sealed_hashes = ids(split, 'sealed_source_sha256', hashes=True)
    if not validation or validation & sealed:
        raise ValueError('Declare validation families separate from sealed test families.')
    # Exclude all rows from any family with a matching sealed source hash.
    sealed |= {row['family'] for row in rows if row.get('source_sha256') in sealed_hashes}
    if validation & sealed:
        raise ValueError('A validation family contains sealed test media.')
    allowed = [row for row in rows if approved(row, 'training', sealed, sealed_hashes)
               and row.get('creator', DEFAULT_CREATOR) == creator and row['domain'] == domain
               and row['goal'] == 'pace' and row['element'] == 'broll' and row['action'] in ACTIONS]
    train = [row for row in allowed if row['family'] not in validation]
    test = [row for row in allowed if row['family'] in validation]
    train_hashes = {row['source_sha256'] for row in train}
    test_hashes = {row['source_sha256'] for row in test}
    if train_hashes & test_hashes:
        raise ValueError('Source bytes appear in both training and validation.')
    source_families = defaultdict(set)
    for row in allowed:
        source_families[row['source_sha256']].add(row['family'])
    if any(len(families) > 1 for families in source_families.values()):
        raise ValueError('Identical source bytes have multiple family IDs. Resolve duplicate lineage.')
    train_votes, test_votes = group(train), group(test)
    if (len({key[2] for key in train_votes}) < 4 or len({key[2] for key in test_votes}) < 2
            or set(train_votes.values()) != set(ACTIONS) or set(test_votes.values()) != set(ACTIONS)):
        raise ValueError('Fit needs training permission for at least 4 independent training families and '
                         '2 validation families, with both presenter and B-roll choices in each split.')
    contexts = summarize(train_votes)
    metrics = evaluate(contexts, train, test, creator, domain)
    improvement = metrics['correct']['learned_with_rag_fallback'] > max(
        metrics['correct']['rules'], metrics['correct']['rag'])
    artifact = dict(schema=SCHEMA, creator=creator, domain=domain, contexts=contexts, metrics=metrics,
                    status='CANDIDATE_FOR_REVIEW' if improvement else 'NO_VALIDATION_GAIN',
                    fit_scope='optional_broll_pace', train_families=sorted({r['family'] for r in train}),
                    train_hashes=sorted(train_hashes), split_sha256=digest(split),
                    training_sha256=digest(sorted((r['id'], r['before'], r['after']) for r in train)),
                    released=False)
    return {**artifact, 'sha256': digest(artifact)}


def predict(artifact, creator, domain, topic, profile, family, source_sha256):
    requested = scope(creator, domain, topic)
    manifest = {key: value for key, value in artifact.items() if key != 'sha256'}
    if (artifact.get('schema') != SCHEMA or artifact.get('sha256') != digest(manifest)
            or (creator, domain) != (artifact.get('creator'), artifact.get('domain'))):
        raise ValueError('Model checksum or creator/domain scope does not match.')
    if profile not in PROFILES or not family or not re.fullmatch('[0-9a-f]{64}', source_sha256):
        raise ValueError('Provide the current recording family, source hash and aspect ratio.')
    if family in artifact['train_families'] or source_sha256 in artifact['train_hashes']:
        raise ValueError('Prediction target overlaps the candidate model’s training footage.')
    estimate_result = estimate(artifact['contexts'], profile, requested['topic'])
    return {**estimate_result, 'policy_status': artifact['status'], 'mode': 'shadow',
            'model_sha256': artifact['sha256'], 'editing_scope': requested}


def cli_fit(args):
    if (args.workspace / 'evaluation-access.json').is_file():
        raise PermissionError('Evaluation workspaces cannot train on production style examples.')
    state = read(args.workspace / 'workspace.json')
    return fit(state.get('style_examples', {}).values(), args.creator, args.domain, read(args.split))


def cli_predict(args):
    return predict(read(args.model), args.creator, args.domain, args.topic,
                   args.profile, args.family, args.source_sha256)


def register(sub):
    train = sub.add_parser('fit', help='Fit a local supervised style model with a validation split')
    train.add_argument('--workspace', type=Path, required=True)
    train.add_argument('--split', type=Path, required=True)
    train.add_argument('--out', type=Path, required=True)
    train.add_argument('--creator', default=DEFAULT_CREATOR)
    train.add_argument('--domain', choices=DOMAINS, required=True)
    recommend = sub.add_parser('predict', help='Test a candidate model on a new optional cutaway')
    recommend.add_argument('--model', type=Path, required=True)
    recommend.add_argument('--creator', default=DEFAULT_CREATOR)
    recommend.add_argument('--domain', choices=DOMAINS, required=True)
    recommend.add_argument('--topic', default='')
    recommend.add_argument('--profile', choices=PROFILES, required=True)
    recommend.add_argument('--family', required=True)
    recommend.add_argument('--source-sha256', required=True)

