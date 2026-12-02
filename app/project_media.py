"""Project-level editing tags and media roles."""

TAGS = {
    'finance': 'Tài chính',
    'real-estate': 'Bất động sản',
    'ai-courses': 'Khóa học AI',
    'insurance': 'Bảo hiểm',
    'logistics': 'Logistics',
    'knowledge': 'Chia sẻ kiến thức',
    'self-development': 'Phát triển bản thân',
}
KINDS = {'broll': 'reference', 'logo': 'graphic', 'poster': 'graphic',
         'logo-animation': 'reference'}


def tags(value):
    if not isinstance(value, list) or any(not isinstance(item, str) or item not in TAGS for item in value):
        raise ValueError('Choose supported editing tags.')
    return list(dict.fromkeys(value))


def names(data):
    return set(data.get('projects', [])) | {job['collection'] for job in data['jobs'].values() if job.get('collection')}


def belongs(asset, job):
    return not asset.get('project_collection') or asset['project_collection'] == job.get('collection')


def broll_available(asset, job):
    if (asset.get('kind'), asset.get('source_role')) != ('reference', 'broll') or not belongs(asset, job):
        return False
    owners = asset.get('owner_jobs', [])
    return job['id'] in owners or (bool(asset.get('project_collection')) and not owners)

