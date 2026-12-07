"""Resource library for the Identity Audit discovery journey.

Two sources, merged at report time:
  1. resources.json       videos, excerpts, books, services (edit by hand)
  2. the essay library     every essay in me.benoitmalige.com/library/library.json,
                           fetched live so a new essay is recommendable as soon as it
                           is published there (bundled snapshot if the fetch fails)

Nothing here invents a link: every URL comes from one of those two files.
"""
import json, os, urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
LIBRARY_URL = 'https://me.benoitmalige.com/library/library.json'
ESSAY_BASE = 'https://thesecondlife.eden.so/newsletter/'
SKIP_TOPICS = {'Announcements & offers'}
MIN_DATE = '2026-01-01'  # older essays are not recommended (Benoit prefers the 2026 writing)


def _excluded():
    with open(os.path.join(_HERE, 'resources.json'), encoding='utf-8') as f:
        return set((json.load(f).get('exclude_essays') or {}).get('slugs') or [])


def _essays():
    skip = _excluded()
    data = None
    try:
        req = urllib.request.Request(LIBRARY_URL, headers={'User-Agent': 'identity-audit'})
        with urllib.request.urlopen(req, timeout=6) as r:
            data = json.loads(r.read().decode('utf-8'))
    except Exception:
        data = None
    if not isinstance(data, list) or not data:
        with open(os.path.join(_HERE, 'library_snapshot.json'), encoding='utf-8') as f:
            data = json.load(f)
    out = []
    for e in data:
        topics = e.get('topics') or []
        if not e.get('slug') or e['slug'] in skip or SKIP_TOPICS.intersection(topics) or str(e.get('date') or '') < MIN_DATE:
            continue
        out.append({
            'id': 'essay:' + e['slug'],
            'title': e.get('title', '').strip(),
            'url': ESSAY_BASE + e['slug'],
            'format': 'essay',
            'free': True,
            'subjects': topics,
            'addresses': [e.get('summary', '').strip()],
            'audience': 'Readers',
            'prerequisites': [],
            'stage': 'discover',
            'available': True,
            'summary': e.get('summary', '').strip(),
            'minutes': e.get('minutes'),
        })
    return out


def load():
    """All resources, keyed by id."""
    with open(os.path.join(_HERE, 'resources.json'), encoding='utf-8') as f:
        manual = json.load(f).get('resources', [])
    res = {}
    for r in manual + _essays():
        if r.get('available', True) and r.get('url') and r.get('id') not in res:
            res[r['id']] = r
    return res


def candidates(res, stage='discover'):
    """What the report may recommend: free, available, at this stage."""
    return {k: r for k, r in res.items() if r.get('stage') == stage and r.get('free')}


def catalog_text(cands):
    """Compact catalog for the model: one line per resource."""
    lines = []
    for r in cands.values():
        subj = ', '.join(r.get('subjects') or [])
        mins = f", {r['minutes']} min" if r.get('minutes') else ''
        lines.append(f"{r['id']} | {r['format']}{mins} | {r['title']} | {r['summary']} | {subj}")
    return '\n'.join(lines)
