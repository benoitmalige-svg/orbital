"""POST /api/diagnosis  (called by Make with the Tally submission)

Replaces the old Railway service. Same contract: Make sends the Tally bundle as JSON,
this returns the PDF, and Make's Gmail step attaches it.

Flow: Tally answers -> fixed-formula scores -> Claude writes the words -> quotes checked
against the answers -> PDF in the website's style.
Needs ANTHROPIC_API_KEY.
"""
from http.server import BaseHTTPRequestHandler
import json, os, re, sys, tempfile, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '_diagnosis'))
from prompt import SYSTEM_PROMPT, SYSTEM_PROMPT_DISCOVERY, THEMES, user_message  # noqa: E402
from generate_report import generate, quote_ok, norm      # noqa: E402
import library                                            # noqa: E402

MODEL = 'claude-sonnet-5-5'
FORM_ID = 'woXLQM'

# Tally's fixed question ids for this form -> q1..q20
IDS = {
    'question_POpz5P': 'q1',  'question_EWKxQA': 'q2',  'question_rP5oAp': 'q3',  'question_4rQKxd': 'q4',
    'question_jPZlQY': 'q5',  'question_2PXKNg': 'q6',  'question_xYrJaE': 'q7',  'question_RPxD5Q': 'q8',
    'question_oGE2MN': 'q9',  'question_Gl6RdO': 'q10', 'question_OGa75M': 'q11', 'question_VJGz56': 'q12',
    'question_POpz5x': 'q13', 'question_EWKxQ2': 'q14', 'question_rP5oAX': 'q15', 'question_4rQKx5': 'q16',
    'question_jPZlQ1': 'q17', 'question_2PXKNM': 'q18', 'question_xYrJak': 'q19', 'question_Za82N5': 'q20',
    'question_Nor76p': 'name', 'question_QV17D1': 'email',
}


def _val(v):
    if isinstance(v, list):
        return ', '.join(str(x) for x in v)
    return '' if v is None else str(v)


def answers_from(payload):
    """Read the answers from Make's Tally bundle (fieldsById), with fallbacks."""
    p = payload.get('data', payload) if isinstance(payload.get('data'), dict) else payload
    out = {}
    by_id = p.get('fieldsById') or {}
    for fid, key in IDS.items():
        if fid in by_id:
            out[key] = _val(by_id[fid])
    if len(out) < 10:
        # Fallback: labels like "7. What are you chasing..." in Make's "fields"
        fields = p.get('fields') or {}
        if isinstance(fields, list):  # raw Tally webhook shape
            fields = {f.get('label', ''): f.get('value') for f in fields}
        for label, v in fields.items():
            m = re.match(r'\s*(\d{1,2})\.', label.replace('&nbsp;', ' '))
            if m:
                out.setdefault('q' + m.group(1), _val(v))
            elif 'imagine doing that' in label:
                out.setdefault('q12', _val(v))
            elif 'name' in label.lower() or 'INPUT_TEXT' in label:
                out.setdefault('name', _val(v))
            elif 'email' in label.lower():
                out.setdefault('email', _val(v))
    return out


LAST_LOOKUP = {}


def eden_journey(email):
    """Fallback: the signup webhook records the journey on the Eden contact seconds after submission."""
    key = os.environ.get('EDEN_API_KEY')
    LAST_LOOKUP.clear(); LAST_LOOKUP['has_key'] = bool(key)
    if not key or not email:
        return None
    import urllib.request, urllib.parse
    from datetime import datetime, timezone
    req = urllib.request.Request('https://api.eden.so/store-app/v1/email-contacts/' + urllib.parse.quote(email.strip().lower()),
                                 headers={'Authorization': 'Bearer ' + key, 'User-Agent': 'benoitmalige-audit/1.0',
                                          'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            d = json.loads(r.read().decode() or '{}')
        c = d.get('contact') or d.get('data') or d
        f = c.get('fields') or {}
        LAST_LOOKUP.update({'top_keys': list(d.keys())[:12], 'contact_keys': list(c.keys())[:20] if isinstance(c, dict) else str(type(c)),
                            'fields': {k: v for k, v in f.items() if 'journey' in k} if isinstance(f, dict) else str(f)[:200]})
        j, at = f.get('audit_journey'), f.get('audit_journey_at')
        if j in ('practice', 'discovery') and at:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(str(at).replace('Z', '+00:00'))).total_seconds()
            if age < 30 * 60:
                return j
    except Exception as e:
        LAST_LOOKUP['error'] = repr(e)[:300]
        print('eden journey lookup:', repr(e))
    return None


def journey_from(payload):
    """'practice' when the person came from the 15-minute video (link carries ?journey=practice),
    'discovery' for every other entry point (website, links page, anything without the marker)."""
    p = payload.get('data', payload) if isinstance(payload.get('data'), dict) else payload
    vals = []
    if isinstance(payload.get('journey'), str):
        vals.append(payload['journey'])
    fields = p.get('fields') or {}
    if isinstance(fields, list):
        vals += [str(f.get('value') or '') for f in fields if str(f.get('label', '')).strip().lower() == 'journey']
    elif isinstance(fields, dict):
        vals += [str(v or '') for k, v in fields.items() if str(k).strip().lower() == 'journey']
    for v in (p.get('fieldsById') or {}).values():
        if isinstance(v, str) and v.strip().lower() in ('practice', 'discovery'):
            vals.append(v)
    vals = [v.strip().lower() for v in vals if v and v.strip()]
    if 'practice' in vals:
        return 'practice'
    if 'discovery' in vals:
        return 'discovery'
    return None  # not in the payload: ask Eden, then default to discovery


def resolve_journey(payload, email):
    j = journey_from(payload)
    if j:
        return j
    # Tally fires the signup webhook and Make at the same moment; give the webhook a few seconds.
    for wait in (3, 5, 8):
        time.sleep(wait)
        j = eden_journey(email)
        if j:
            return j
    return 'discovery'


def ask_model(answers, feedback=None, journey='practice', catalog=None):
    import anthropic
    client = anthropic.Anthropic(api_key=os.environ['ANTHROPIC_API_KEY'], max_retries=4)
    system = SYSTEM_PROMPT_DISCOVERY if journey == 'discovery' else SYSTEM_PROMPT
    messages = [{'role': 'user', 'content': user_message(answers, catalog if journey == 'discovery' else None)}]
    if feedback:
        messages += [{'role': 'assistant', 'content': feedback[0]},
                     {'role': 'user', 'content': feedback[1]}]
    last = None
    for attempt in range(3):
        try:
            r = client.messages.create(model=MODEL, max_tokens=16000, system=system, messages=messages)
            raw = ''.join(getattr(blk, 'text', '') for blk in r.content if getattr(blk, 'type', '') == 'text').strip()
            raw = re.sub(r'^```(json)?|```$', '', raw).strip()
            m = re.search(r'\{.*\}', raw, re.S)
            return raw, json.loads(m.group(0) if m else raw)
        except Exception as e:  # overloaded or a JSON slip: try again
            last = e
            time.sleep(4 * (attempt + 1))
    raise last


def bad_quotes(answers, a):
    bad = []
    for ct in a.get('contradictions', []):
        for side in ('a', 'b'):
            q = ct.get(side, {})
            if not quote_ok(answers, q.get('q', ''), q.get('quote', '')):
                bad.append(q)
    for ev in a.get('evidence', []):
        if not quote_ok(answers, ev.get('q', ''), ev.get('quote', '')):
            bad.append(ev)
    for ex in a.get('explore', []) or []:
        for qt in quoted_spans(ex.get('why', '')):
            if not any_answer_has(answers, qt):
                bad.append({'q': 'explore ' + str(ex.get('id')), 'quote': qt})
    return bad


_QUOTED = re.compile(r'[\u201c"]([^\u201d"]{3,})[\u201d"]')

def quoted_spans(t):
    return _QUOTED.findall(t or '')

def any_answer_has(answers, quote):
    n = norm(quote)
    return bool(n) and any(n in norm(v) for k, v in answers.items() if k.startswith('q'))


BANNED = ['resonate', 'sit with', 'journey', 'worthy', 'healing', 'trauma', 'authentic self', 'unlock', 'transform',
          'empower', 'deep dive', 'game-changer', 'game changer', 'manifest', 'inner child', 'wound']
STYLE = [
    (re.compile(r'\u2014'), 'em dash'),
    (re.compile(r"\b(?:it'?s|it is|this is|that'?s|is|was)\s+not\b[^.!?]{0,80},\s*(?:but\s+)?(?:it'?s|it is|this is|that'?s)\b", re.I), '"it\'s not X, it\'s Y"'),
    (re.compile(r"\bnot\b[^.!?]{1,80},\s*but\b", re.I), '"not X, but Y"'),
    (re.compile(r",\s+not\s+(?:a |an |the )?[\w']+[.!?]", re.I), '"X, not Y"'),
    (re.compile(r"(?:^|[.!?]\s+)Not\b[^.!?]*[.!?]\s+Just\b"), '"Not X. Just Y"'),
]

def _strings(o):
    if isinstance(o, str): yield o
    elif isinstance(o, dict):
        for v in o.values(): yield from _strings(v)
    elif isinstance(o, list):
        for v in o: yield from _strings(v)

def style_issues(a):
    out = []
    for t in _strings(a):
        for rx, name in STYLE:
            m = rx.search(t)
            if m: out.append(f'{name} in "{t[:90]}"')
        low = t.lower()
        for w in BANNED:
            if re.search(r'\b' + re.escape(w) + r'\b', low): out.append(f'banned word "{w}" in "{t[:90]}"')
    return out

def _fix_dashes(o):
    if isinstance(o, str): return o.replace(' \u2014 ', ', ').replace('\u2014', ', ')
    if isinstance(o, dict): return {k: _fix_dashes(v) for k, v in o.items()}
    if isinstance(o, list): return [_fix_dashes(v) for v in o]
    return o


def analyse(answers, journey='practice'):
    cands = library.candidates(library.load()) if journey == 'discovery' else {}
    catalog = library.catalog_text(cands) if cands else None
    raw, a = ask_model(answers, journey=journey, catalog=catalog)
    bad, sty = bad_quotes(answers, a), style_issues(a)
    if bad or sty:
        parts = []
        if bad:
            parts.append('These quotes are not word for word from the answers they cite: '
                         + '; '.join(f"{b.get('q')}: \"{b.get('quote')}\"" for b in bad) + '.')
        if sty:
            parts.append('These break the voice rules: ' + '; '.join(sty[:12]) + '.')
        note = ' '.join(parts) + ' Return the full JSON again with these fixed and everything else kept.'
        try:
            raw2, a2 = ask_model(answers, (raw, note), journey=journey, catalog=catalog)
            if len(bad_quotes(answers, a2)) + len(style_issues(a2)) < len(bad) + len(sty):
                a = a2
        except Exception:
            pass
    a = _fix_dashes(a)
    # Last line of defence: never print a quote the person didn't write.
    a['contradictions'] = [ct for ct in a.get('contradictions', [])
                           if all(quote_ok(answers, ct.get(s, {}).get('q', ''), ct.get(s, {}).get('quote', '')) for s in 'ab')]
    a['evidence'] = [e for e in a.get('evidence', []) if quote_ok(answers, e.get('q', ''), e.get('quote', ''))]
    if not a.get('firstName'):
        a['firstName'] = (answers.get('name') or '').strip().split(' ')[0]
    a['journey'] = journey
    if journey == 'discovery':
        a['explore'] = clean_explore(answers, a.get('explore'), cands)
        if len(a['explore']) < 3 and not (a.get('fallback') or '').strip():
            exps = a.get('experiments') or []
            a['fallback'] = exps[0].get('detail', '') if exps else ''
        if a.get('theme') not in THEMES:
            a['theme'] = None
    return a


def clean_explore(answers, items, cands):
    """Keep only real catalog ids, once each, at most 3, with checked quotes."""
    out, seen = [], set()
    for ex in items or []:
        rid = str(ex.get('id', '')).strip()
        why = (ex.get('why') or '').strip()
        if rid not in cands or rid in seen or not why:
            continue
        if any(not any_answer_has(answers, q) for q in quoted_spans(why)):
            continue  # never print words they didn't write
        r = cands[rid]
        out.append({'id': rid, 'why': why, 'title': r['title'], 'url': r['url'], 'format': r['format'],
                    'minutes': r.get('minutes')})
        seen.add(rid)
        if len(out) == 3:
            break
    return out


# Resources that also appear in the discovery emails. When the report already
# recommended one, the matching email is skipped (tag "seen: <id>").
EMAIL_RESOURCES = {  # resource id -> short tag code (Eden tag names must stay short)
    'video-gap': 'video',
    'essay:why-you-know-what-to-do-and-still-don-t-do-it': 'know-do',
    'essay:you-have-3-brains-and-2-of-them-don-t-speak-english': '3-brains',
    'essay:killing-your-personality': 'personality',
    'essay:what-if-your-personality-started-as-a-decision': 'decision-personality',
    'essay:how-to-tell-if-you-re-about-to-make-a-bad-decision': 'bad-decision',
    'essay:you-re-asking-the-right-questions-in-the-wrong-order': 'wrong-order',
    'essay:an-identity-worth-keeping-is-one-the-past-cannot-prove': 'identity-keeping',
    'essay:the-words-that-write-your-life': 'words',
    'essay:the-prison-you-build-while-trying-to-prove-you-belong': 'prove-belong',
    'essay:why-they-ll-never-get-you-and-why-that-s-okay': 'never-get-you',
    'essay:you-don-t-owe-your-potential-anything-2': 'potential',
    'essay:the-gift-of-limits': 'limits',
}


def eden_tags(a):
    """Only these go to the email system: the theme, and which email resources the report already gave.
    Never the answers, quotes or observations."""
    tags = []
    if a.get('theme'):
        tags.append('audit theme: ' + a['theme'])
    for ex in a.get('explore') or []:
        if ex['id'] in EMAIL_RESOURCES:
            tags.append('seen: ' + EMAIL_RESOURCES[ex['id']])
    return tags


def push_to_eden(email, tags):
    key = os.environ.get('EDEN_API_KEY')
    if not key or not email or not tags:
        return False
    import urllib.request
    body = json.dumps({'email': email.strip().lower(), 'tags': tags}).encode()
    req = urllib.request.Request('https://api.eden.so/store-app/v1/email-contacts', data=body, method='POST',
                                 headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
                                          'User-Agent': 'benoitmalige-audit/1.0', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return 200 <= r.status < 300
    except Exception as e:
        print('eden tag error:', repr(e))
        return False


class handler(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        self._json(200, {'status': 'ok', 'model': MODEL})

    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
            payload = json.loads(self.rfile.read(n) or b'{}')
            form = payload.get('formId') or (payload.get('data') or {}).get('formId')
            if form != FORM_ID:
                return self._json(400, {'error': 'unknown form'})
            answers = answers_from(payload)
            if sum(1 for k in answers if k.startswith('q')) < 15:
                return self._json(400, {'error': 'missing answers'})
            journey = (payload.get('journey') if self.headers.get('X-Debug') == 'json' and payload.get('journey')
                       in ('practice', 'discovery') else resolve_journey(payload, answers.get('email', '')))
            a = analyse(answers, journey)
            debug = self.headers.get('X-Debug') == 'json'
            if journey == 'discovery' and not debug:
                push_to_eden(answers.get('email', ''), eden_tags(a))
            if debug:
                return self._json(200, {'journey': journey, 'lookup': LAST_LOOKUP, 'eden_tags': eden_tags(a) if journey == 'discovery' else [],
                                        'answers': answers, 'analysis': a})
            tmp = tempfile.NamedTemporaryFile(suffix='.pdf', delete=False); tmp.close()
            generate(answers, a, tmp.name)
            pdf = open(tmp.name, 'rb').read()
            name = re.sub(r'[^A-Za-z0-9_-]', '', (a.get('firstName') or '').split(' ')[0])[:40]
            fname = f'{name}-Identity-Audit.pdf' if name else 'Identity-Audit.pdf'
            self.send_response(200)
            self.send_header('Content-Type', 'application/pdf')
            self.send_header('Content-Disposition', f'attachment; filename="{fname}"')
            self.send_header('Content-Length', str(len(pdf)))
            self.end_headers(); self.wfile.write(pdf)
        except Exception as e:
            print('diagnosis error:', repr(e))
            self._json(500, {'error': str(e)})
