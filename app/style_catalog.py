"""Versioned domain defaults and the creator/domain/topic scope for style reuse."""
import re
import unicodedata

VERSION = 1
DEFAULT_CREATOR = 'local-creator'
DOMAINS = {
    'finance': 'Tài chính',
    'real_estate': 'Bất động sản',
    'ai_tutorial': 'Khóa học AI',
    'insurance': 'Bảo hiểm',
    'logistics': 'Logistics',
    'knowledge': 'Chia sẻ kiến thức',
    'personal_growth': 'Phát triển bản thân',
}
DOMAINS_BY_TAG = {
    'finance': 'finance', 'real-estate': 'real_estate', 'ai-courses': 'ai_tutorial',
    'insurance': 'insurance', 'logistics': 'logistics',
    'knowledge': 'knowledge', 'self-development': 'personal_growth',
}
DOMAIN_GUIDES = {
    'finance': 'Keep Vietnamese diacritics, units and comparison periods exact. Label illustrative charts.',
    'real_estate': 'Keep location, measurements and property identity exact. A generic room cannot establish a listing feature.',
    'ai_tutorial': 'Preserve the real control, click and result. Request the missing recording for each unsupported step.',
    'insurance': 'Keep plan names, eligibility, exclusions and coverage limits exact. Generic footage is illustration.',
    'logistics': 'Keep shipment stages, routes, time units and status exact. Stock footage cannot prove a delivery or scan.',
    'knowledge': 'Use one legible visual per explanation. Keep definitions and examples distinguishable.',
    'personal_growth': 'Prioritize the speaker and a readable takeaway. Use illustration only for concrete points.',
}
DOMAIN_PARAMS = {
    'finance': dict(theme='charcoal', box_style='lines', treatment='static', caption_style='clean'),
    'real_estate': dict(theme='paper', treatment='fade', entrance_frames=10, caption_style='clean'),
    'ai_tutorial': dict(theme='paper', treatment='static', caption_style='focus', control_at_contact=True),
    'insurance': dict(theme='paper', treatment='static', caption_style='clean', font_size=58),
    'logistics': dict(theme='charcoal', treatment='slide', entrance_frames=7, caption_style='clean'),
    'knowledge': dict(theme='paper', treatment='fade', caption_style='focus'),
    'personal_growth': dict(theme='brand', treatment='fade', entrance_frames=12, sfx_enabled=False),
}


def topic_id(value):
    if not isinstance(value, str):
        raise ValueError('Use a short topic label.')
    normalized = unicodedata.normalize('NFC', ' '.join(value.casefold().split()))
    if len(normalized) > 60 or any(not (char.isalnum() or char in ' -') for char in normalized):
        raise ValueError('Use letters, numbers, spaces or hyphens in a topic.')
    return normalized


def scope(creator=DEFAULT_CREATOR, domain='', topic=''):
    if not isinstance(creator, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', creator):
        raise ValueError('Use a stable creator ID with lowercase ASCII letters, digits, hyphens or underscores.')
    if not isinstance(domain, str) or domain and domain not in DOMAINS:
        raise ValueError('Choose a supported editing domain.')
    normalized = topic_id(topic)
    if normalized and not domain:
        raise ValueError('Choose a domain for this topic.')
    return dict(creator=creator, domain=domain, topic=normalized)


def for_job(data, job):
    if job.get('editing_scope'):
        return scope(**job['editing_scope'])
    domains = {DOMAINS_BY_TAG[tag] for tag in data.get('project_tags', {}).get(job.get('collection'), [])
               if tag in DOMAINS_BY_TAG}
    return scope(domain=next(iter(domains)) if len(domains) == 1 else '')


def preset(domain, creator):
    from revisions import digest
    from series_library import params

    name = DOMAINS[domain]
    settings = params(DOMAIN_PARAMS[domain])
    locked = list(settings)
    checksum = digest([domain, VERSION, creator, settings, locked])
    return dict(name=name, version=VERSION, creator=creator, series=domain, kind='domain_preset',
                params=settings, locked_fields=locked, sha256=checksum, model_requested='rules',
                approval='Built-in editorial defaults', preset_origin='curated_rules')
