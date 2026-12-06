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
from prompt import SYSTEM_PROMPT, user_message          # noqa: E402
from generate_report import generate, quote_ok           # noqa: E402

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


def ask_model(answers, feedback=None):
    import anthropic
    client = anthropic.Anthropic(api_key=os.environ['ANTHROPIC_API_KEY'], max_retries=4)
    messages = [{'role': 'user', 'content': user_message(answers)}]
    if feedback:
        messages += [{'role': 'assistant', 'content': feedback[0]},
                     {'role': 'user', 'content': feedback[1]}]
    last = None
    for attempt in range(3):
        try:
            r = client.messages.create(model=MODEL, max_tokens=4000, system=SYSTEM_PROMPT, messages=messages)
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
    return bad


def analyse(answers):
    raw, a = ask_model(answers)
    bad = bad_quotes(answers, a)
    if bad:
        note = ('These quotes are not word for word from the answers they cite: '
                + '; '.join(f"{b.get('q')}: \"{b.get('quote')}\"" for b in bad)
                + '. Return the full JSON again with every quote copied exactly from the cited answer.')
        try:
            raw2, a2 = ask_model(answers, (raw, note))
            if len(bad_quotes(answers, a2)) < len(bad):
                a = a2
        except Exception:
            pass
    # Last line of defence: never print a quote the person didn't write.
    a['contradictions'] = [ct for ct in a.get('contradictions', [])
                           if all(quote_ok(answers, ct.get(s, {}).get('q', ''), ct.get(s, {}).get('quote', '')) for s in 'ab')]
    a['evidence'] = [e for e in a.get('evidence', []) if quote_ok(answers, e.get('q', ''), e.get('quote', ''))]
    if not a.get('firstName'):
        a['firstName'] = (answers.get('name') or '').strip().split(' ')[0]
    return a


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
            a = analyse(answers)
            tmp = tempfile.NamedTemporaryFile(suffix='.pdf', delete=False); tmp.close()
            generate(answers, a, tmp.name)
            pdf = open(tmp.name, 'rb').read()
            name = re.sub(r'[^A-Za-z0-9_-]', '', (a.get('firstName') or 'report'))[:40] or 'report'
            self.send_response(200)
            self.send_header('Content-Type', 'application/pdf')
            self.send_header('Content-Disposition', f'attachment; filename="diagnosis_{name}.pdf"')
            self.send_header('Content-Length', str(len(pdf)))
            self.end_headers(); self.wfile.write(pdf)
        except Exception as e:
            print('diagnosis error:', repr(e))
            self._json(500, {'error': str(e)})
