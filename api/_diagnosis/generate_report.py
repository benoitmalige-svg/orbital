"""Identity Diagnosis PDF (v4): A5, single column, built for phones. Styled like benoitmalige.com.

generate(answers, analysis, path)
  answers:  {'name', 'q1'..'q20'}  exactly what they submitted
  analysis: JSON written by the model (see prompt.py)
Scores come from scoring.py (fixed formula), never from the model.
"""
from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit
from datetime import datetime
from zoneinfo import ZoneInfo
import json, math, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scoring import score, ORDER

_fd = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts')
pdfmetrics.registerFont(TTFont('Geist',    os.path.join(_fd, 'Geist-Regular.ttf')))
pdfmetrics.registerFont(TTFont('GeistMed', os.path.join(_fd, 'Geist-Medium.ttf')))
pdfmetrics.registerFont(TTFont('Mono',     os.path.join(_fd, 'GeistMono-Regular.ttf')))

INK, PAPER = HexColor('#111111'), HexColor('#F8F7F4')
ON_INK, ON_INK_2, ON_INK_3, RULE_INK = HexColor('#F2F0EB'), HexColor('#B5B2AB'), HexColor('#8C8A85'), HexColor('#34332F')
TEXT, TEXT_2, TEXT_3, RULE, STONE = HexColor('#191919'), HexColor('#4A4A4A'), HexColor('#6B6B6B'), HexColor('#D8D6D1'), HexColor('#ECE9E3')
FAINT = HexColor('#BDBAB3')

PROTOCOL_URL = 'https://60days.benoitmalige.com/?utm_source=diagnosis&utm_medium=pdf'
W, H = A5
MAR = 14 * mm
TW = W - 2 * MAR
TOP = H - 22 * mm
BOTTOM = 20 * mm
BODY, LEAD = 10.5, 15.5

WANTS = ['to be loved', 'to be enough', 'to be free', 'to be seen', 'to be safe', 'to be at peace', 'to be yourself', 'to belong']

# All scales run aligned (left) -> misaligned (right)
SCALES = [
    ('q1',  'Feeling you should be happier', ['Never', 'Sometimes', 'Often', 'Almost every day']),
    ('q3',  'Work you would keep without the money', ['All of it', 'About half', 'Maybe less than 20%', 'None. I would burn it all down.']),
    ('q5',  'Daily energy', ['Focused and free', 'Efficient but tense', 'Productive but drained', 'Running on autopilot']),
    ('q6',  'Right after a goal', ['Pride that lasts', 'Relief that it’s over', 'Immediate pressure to set the next one', 'Nothing. Just the next checkbox']),
    ('q15', 'Readiness to rebuild', ['Already in motion', 'Ready to act', 'Gathering courage', 'Just thinking about it']),
]
QLABEL = {'q1': 'Q1 · Happier', 'q2': 'Q2 · When you stop', 'q3': 'Q3 · Money', 'q4': 'Q4 · Drive', 'q5': 'Q5 · Energy',
          'q6': 'Q6 · After a goal', 'q7': 'Q7 · Chasing', 'q8': 'Q8 · Truer', 'q9': 'Q9 · What stops you',
          'q10': 'Q10 · Mirror', 'q11': 'Q11 · Rebuild', 'q12': 'Q12 · Rebuild feels', 'q13': 'Q13 · Bottleneck',
          'q14': 'Q14 · Winning', 'q15': 'Q15 · Readiness', 'q16': 'Q16 · Looking back', 'q17': 'Q17 · Closer truth',
          'q18': 'Q18 · Age 20', 'q19': 'Q19 · One year', 'q20': 'Q20 · Hurts more'}

NOTE = [
    "I can't read every answer myself. I'd like to, but I'd rather be honest with you than pretend.",
    "What I can share is the shortcut I use on myself. People want very few things, and the same few drive most of "
    "what we chase. When you put your own answers side by side, you can see which one is driving yours, and where "
    "your answers disagree with each other.",
    "That's what this report does. I hope it's as useful to you as it has been to me.",
]
HOW = [
    ('Your answers only', 'Your 20 answers and nothing else. No profile, no outside data.'),
    ('A fixed formula', 'The map weighs your multiple-choice answers on a fixed scale. The same answers always give the same map.'),
    ('Your exact words', 'Every quote is checked word for word against what you wrote. A quote that fails is left out.'),
    ('Written by AI, with rules', 'An AI model writes the text under rules I set: no invented facts or numbers, no diagnosis, '
     'and any guess is marked as one.'),
]
CARE = ("One honest note. You told me you feel you should be happier almost every day, and that something feels empty. "
        "If that has been with you for a while, it's worth talking about with a doctor or a therapist too. "
        "This report can't see that, and it isn't a diagnosis. It's just the honest thing to say.")
DISC = ("A reflective tool for personal insight only. Not a clinical assessment, psychological evaluation, or substitute "
        "for professional care, and not medical, psychiatric, therapeutic or legal advice. Benoit Malige and The Second Life "
        "are not licensed mental health professionals. If you are in distress or crisis, contact a qualified provider or a "
        "crisis helpline immediately.")


def norm(s):
    s = (s or '').lower().replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s\']', ' ', s)).strip()

def quote_ok(answers, q, quote):
    return bool(quote) and norm(quote) in norm(answers.get(q, ''))

def short_quote(t, words=14):
    w = (t or '').strip().split()
    return ' '.join(w[:words]).rstrip('.,;:') + ('…' if len(w) > words else '')

def needs_care(ans):
    a1, a2, a6 = norm(ans.get('q1')), norm(ans.get('q2')), norm(ans.get('q6'))
    return a1.startswith('almost every day') and (a2.startswith('emptiness') or a6.startswith('nothing'))


class Doc:
    def __init__(self, path, name):
        self.c = canvas.Canvas(path, pagesize=A5)
        self.c.setTitle('Identity Diagnosis · ' + name); self.c.setAuthor('Benoit Malige')
        self.name, self.n, self.y, self.dark = name, 0, TOP, False

    def lines(self, t, f, s, w): return simpleSplit(t or '', f, s, w)
    def h(self, t, f, s, w, ld): return len(self.lines(t, f, s, w)) * ld
    def text(self, t, x, y, w, f='Geist', s=BODY, col=None, ld=None):
        ld = ld or s * 1.48; c = self.c; c.setFont(f, s); c.setFillColor(col or (ON_INK if self.dark else TEXT))
        for ln in self.lines(t, f, s, w):
            c.drawString(x, y, ln); y -= ld
        return y
    def label(self, t, x, y, col=None, s=7.5, right=False, center=False):
        c = self.c; c.setFont('Mono', s); c.setFillColor(col or (ON_INK_3 if self.dark else TEXT_3))
        t = t.upper()
        if right: c.drawRightString(x, y, t)
        elif center: c.drawCentredString(x, y, t)
        else: c.drawString(x, y, t)
    def rule(self, x, y, w, col=None, t=0.5):
        c = self.c; c.setStrokeColor(col or (RULE_INK if self.dark else RULE)); c.setLineWidth(t); c.line(x, y, x + w, y)

    def page(self, dark=False):
        if self.n: self.footer(); self.c.showPage()
        self.n += 1; self.dark = dark
        self.c.setFillColor(INK if dark else PAPER); self.c.rect(0, 0, W, H, fill=1, stroke=0)
        self.label('Identity Diagnosis', MAR, H - 10 * mm, s=6.5)
        self.label(self.name, W - MAR, H - 10 * mm, s=6.5, right=True)
        self.y = TOP
    def footer(self):
        self.label('The Second Life · Confidential', MAR, 9 * mm, s=6)
        self.label(str(self.n), W - MAR, 9 * mm, s=6, right=True)
    def need(self, h):
        if self.y - h < BOTTOM: self.page(self.dark)
    def section(self, num, title, deck=None, fresh=True, room=70 * mm):
        if fresh or self.y - room < BOTTOM:
            self.page()
        else:
            self.y -= 8 * mm
        self.label(num, MAR, self.y); self.rule(MAR + 7 * mm, self.y + 1.2, 20 * mm)
        self.y -= 9 * mm
        self.y = self.text(title, MAR, self.y, TW, 'GeistMed', 17, TEXT, 21) - 2 * mm
        if deck:
            self.y = self.text(deck, MAR, self.y, TW, 'Geist', 9.5, TEXT_3, 14) - 4 * mm
        self.y -= 3 * mm
    def save(self):
        self.footer(); self.c.save()


def radar(c, cx, cy, R, sc):
    angles = [90, 0, 270, 180]
    def pt(a, r): return cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))
    for pct in (50, 100):
        ps = [pt(a, R * pct / 100) for a in angles]
        p = c.beginPath(); p.moveTo(*ps[0]); [p.lineTo(*q) for q in ps[1:]]; p.close()
        c.setStrokeColor(RULE); c.setLineWidth(0.5); c.drawPath(p, stroke=1, fill=0)
    for a in angles:
        c.setStrokeColor(RULE); c.line(cx, cy, *pt(a, R))
    vals = [sc[k]['misalignment'] or 0 for k in ORDER]
    ps = [pt(a, R * max(v, 3) / 100) for a, v in zip(angles, vals)]
    p = c.beginPath(); p.moveTo(*ps[0]); [p.lineTo(*q) for q in ps[1:]]; p.close()
    c.setFillColor(HexColor('#DCD8D0')); c.setStrokeColor(TEXT); c.setLineWidth(1.1); c.drawPath(p, stroke=1, fill=1)
    for q in ps:
        c.setFillColor(TEXT); c.circle(q[0], q[1], 1.8, fill=1, stroke=0)
    for a, k, (dx, dy) in zip(angles, ORDER, [(0, 7), (6, -2), (0, -12), (-6, -2)]):
        x, y = pt(a, R)
        c.setFont('Mono', 7); c.setFillColor(TEXT_2)
        t = sc[k]['label'].upper()
        if dx > 0: c.drawString(x + dx, y + dy, t)
        elif dx < 0: c.drawRightString(x + dx, y + dy, t)
        else: c.drawCentredString(x, y + dy, t)


def generate(answers, a, path):
    name = (a.get('firstName') or answers.get('name') or 'You').strip().split(' ')[0]
    sc = score(answers)
    d = Doc(path, name); c = d.c
    today = datetime.now(ZoneInfo('America/Cancun')).strftime('%B %-d, %Y')

    # ============ Cover ============
    d.page(dark=True)
    y = H - 34 * mm
    d.label('Prepared for', MAR, y); y -= 8 * mm
    c.setFont('GeistMed', 20); c.setFillColor(ON_INK); c.drawString(MAR, y, name); y -= 6 * mm
    d.label(today, MAR, y); y -= 18 * mm
    d.label(f"Misalignment · 0–100 · from {sc['used']} of your answers", MAR, y); y -= 17 * mm
    c.setFont('GeistMed', 56); c.setFillColor(ON_INK); c.drawString(MAR - 1, y, str(sc['overall']))
    y -= 13 * mm
    y = d.text(a.get('headline', ''), MAR, y, TW, 'GeistMed', 15.5, ON_INK, 20.5) - 4 * mm
    y = d.text(a.get('shortVersion', ''), MAR, y, TW, 'Geist', 9.5, ON_INK_2, 14) - 9 * mm
    if y - 52 * mm < 16 * mm:
        d.c.setFont('Mono', 7); d.c.setFillColor(ON_INK_3)
        d.c.drawString(MAR, 16 * mm, 'SEVEN SECTIONS · ABOUT 8 MINUTES TO READ')
        toc = []
    else:
        d.rule(MAR, y, TW); y -= 7 * mm
        d.label('Inside · About 8 minutes to read', MAR, y); y -= 6 * mm
        toc = ['Your map', 'What your answers keep circling', 'The loop it creates', 'Where your answers disagree',
               'Questions worth answering', 'Try this week', 'Where this leads']
    for i, t in enumerate(toc):
        c.setFont('Mono', 7); c.setFillColor(ON_INK_3); c.drawString(MAR, y, f'0{i+1}')
        c.setFont('Geist', 9); c.setFillColor(ON_INK_2); c.drawString(MAR + 8 * mm, y, t); y -= 5.2 * mm

    # ============ Note + how it works ============
    d.page()
    d.label('A note from Benoit', MAR, d.y); d.y -= 8 * mm
    for para in NOTE:
        d.y = d.text(para, MAR, d.y, TW, 'Geist', 11, TEXT, 16.5) - 4 * mm
    c.setFont('GeistMed', 11); c.setFillColor(TEXT); c.drawString(MAR, d.y, 'Benoit'); d.y -= 13 * mm
    d.label('How this report works', MAR, d.y); d.y -= 3 * mm
    for t, b in HOW:
        hh = d.h(b, 'Geist', 8.5, TW, 12) + 9.5 * mm
        d.rule(MAR, d.y, TW)
        c.setFont('GeistMed', 9.5); c.setFillColor(TEXT); c.drawString(MAR, d.y - 5 * mm, t)
        d.text(b, MAR, d.y - 9 * mm, TW, 'Geist', 8.5, TEXT_2, 12)
        d.y -= hh
    d.rule(MAR, d.y, TW)
    d.y -= 6 * mm
    if d.y - (d.h(DISC, 'Geist', 6.5, TW, 9) + 5 * mm) < 13 * mm: d.page()
    d.label('Important notice', MAR, d.y, s=6); d.y -= 4 * mm
    d.text(DISC, MAR, d.y, TW, 'Geist', 6.5, TEXT_3, 9)

    # ============ 01 Map ============
    d.section('01', 'Your misalignment map',
              'Four sections of the questionnaire. Further out means a bigger gap between how you live and what your answers say you want.')
    R = 17 * mm
    radar(c, W / 2, d.y - R - 5 * mm, R, sc)
    d.y -= 2 * R + 16 * mm
    for k in ORDER:
        v = sc[k]['misalignment'] or 0
        why = (a.get('axes') or {}).get(k, '')
        if d.y - (11 * mm + d.h(why, 'Geist', 8.5, TW, 12)) < 13 * mm: d.page()
        c.setFont('GeistMed', 11); c.setFillColor(TEXT); c.drawString(MAR, d.y, sc[k]['label'])
        c.drawRightString(W - MAR, d.y, str(v))
        d.label(f"from {sc[k]['answered']} answers", MAR + 30 * mm, d.y + 0.5, s=6.5)
        d.y -= 3.2 * mm
        c.setFillColor(RULE); c.rect(MAR, d.y, TW, 1.1, fill=1, stroke=0)
        c.setFillColor(TEXT); c.rect(MAR, d.y, TW * v / 100, 1.1, fill=1, stroke=0)
        d.y -= 5 * mm
        d.y = d.text(why, MAR, d.y, TW, 'Geist', 8.5, TEXT_2, 12) - 3 * mm

    d.page()
    d.label('01 · Where you placed yourself', MAR, d.y); d.y -= 4 * mm
    d.y = d.text('Left is aligned. Right is the gap.', MAR, d.y, TW, 'Geist', 9, TEXT_3, 13) - 6 * mm
    for q, lbl, opts in SCALES:
        ans = norm(answers.get(q, ''))
        idx = next((j for j, o in enumerate(opts) if ans and (norm(o) == ans or ans.startswith(norm(o)[:16]) or norm(o).startswith(ans[:16]))), None)
        d.need(30 * mm)
        d.label(lbl, MAR, d.y, TEXT_2); d.y -= 7 * mm
        if idx is not None:
            d.y = d.text(opts[idx], MAR, d.y, TW, 'GeistMed', 10.5, TEXT, 14) - 2.5 * mm
        ly = d.y
        d.rule(MAR, ly, TW, RULE, 0.8)
        xs = [MAR + TW * j / 3 for j in range(4)]
        for j, px in enumerate(xs):
            on = j == idx
            c.setFillColor(TEXT if on else PAPER); c.setStrokeColor(TEXT if on else FAINT); c.setLineWidth(0.8)
            c.circle(px, ly, 3 if on else 2, fill=1, stroke=1)
        lw = TW / 2 - 4 * mm
        l0 = simpleSplit(opts[0], 'Geist', 7, lw); l3 = simpleSplit(opts[3], 'Geist', 7, lw)
        c.setFont('Geist', 7); c.setFillColor(TEXT_3)
        for i, ln in enumerate(l0): c.drawString(xs[0], ly - 5 * mm - i * 9, ln)
        for i, ln in enumerate(l3): c.drawRightString(xs[3], ly - 5 * mm - i * 9, ln)
        d.y = ly - 5 * mm - max(len(l0), len(l3)) * 9 - 8 * mm

    # ============ 02 Core want ============
    want = (a.get('coreWant') or '').strip().lower()
    d.section('02', 'What your answers keep circling',
              'People want very few things, and the same few drive most of what we chase and react to.')
    d.label('To be…', MAR, d.y); d.y -= 4 * mm
    cw, ch, gap = (TW - 3 * 2.5 * mm) / 4, 10 * mm, 2.5 * mm
    for i, wnt in enumerate(WANTS):
        col, row = i % 4, i // 4
        x = MAR + col * (cw + gap); yb = d.y - (row + 1) * ch - row * gap
        on = wnt == want
        c.setFillColor(INK if on else PAPER); c.setStrokeColor(INK if on else HexColor('#CFCFCF')); c.setLineWidth(0.6)
        c.rect(x, yb, cw, ch, fill=1, stroke=1)
        c.setFont('GeistMed' if on else 'Geist', 8.5); c.setFillColor(ON_INK if on else TEXT_3)
        c.drawCentredString(x + cw / 2, yb + ch / 2 - 3, wnt.replace('to be ', '').replace('to ', '').capitalize())
    d.y -= 2 * ch + gap + 9 * mm
    d.y = d.text(a.get('coreWantWhy', ''), MAR, d.y, TW, 'GeistMed', 11.5, TEXT, 16.5) - 3 * mm
    d.y = d.text("If this doesn't fit, cross it out and write the one that does.", MAR, d.y, TW, 'Geist', 8.5, TEXT_3, 12) - 7 * mm
    evs = (a.get('evidence') or [])[:3]
    d.need(8 * mm + sum(d.h('“' + e.get('quote', '') + '”', 'Geist', 10, TW, 14.5) + 9 * mm for e in evs))
    d.label('The evidence, in your words', MAR, d.y); d.y -= 3 * mm
    for ev in evs:
        d.rule(MAR, d.y, TW); d.y -= 5 * mm
        d.label(QLABEL.get(ev.get('q', ''), ''), MAR, d.y, s=6.5); d.y -= 5 * mm
        d.y = d.text('“' + ev.get('quote', '') + '”', MAR, d.y, TW, 'Geist', 10, TEXT, 14.5) - 2 * mm

    # ============ 03 Loop ============
    loop = a.get('loop') or {}
    d.section('03', 'The loop it creates', 'What keeps the pattern running, built from your answers.')
    steps = [('Sets it off', loop.get('trigger', '')), ('You feel', loop.get('feeling', '')), ('You do', loop.get('move', '')),
             ('It pays you', loop.get('payoff', '')), ('Then it costs', loop.get('cost', ''))]
    bx, bw = MAR + 9 * mm, TW - 9 * mm
    top = d.y
    for i, (lbl, val) in enumerate(steps):
        bh = 13 * mm
        yb = d.y - bh
        c.setFillColor(PAPER); c.setStrokeColor(TEXT); c.setLineWidth(0.7); c.rect(bx, yb, bw, bh, fill=1, stroke=1)
        d.label(lbl, bx + 4 * mm, d.y - 4.5 * mm, s=6.5)
        ln = simpleSplit(val, 'GeistMed', 10, bw - 8 * mm)[:1]
        c.setFont('GeistMed', 10); c.setFillColor(TEXT); c.drawString(bx + 4 * mm, d.y - 10 * mm, ln[0] if ln else '')
        if i < 4:
            ax = bx + bw / 2
            c.setStrokeColor(TEXT_3); c.setLineWidth(0.7); c.line(ax, yb, ax, yb - 4 * mm)
            p = c.beginPath(); p.moveTo(ax, yb - 4 * mm); p.lineTo(ax - 2, yb - 4 * mm + 3.2); p.lineTo(ax + 2, yb - 4 * mm + 3.2); p.close()
            c.setFillColor(TEXT_3); c.drawPath(p, stroke=0, fill=1)
        d.y = yb - 4 * mm
    # return line: from last box back up to the first, on the left
    lx = MAR + 3 * mm
    c.setStrokeColor(TEXT_3); c.setLineWidth(0.7)
    c.line(bx, d.y + 4 * mm + 6.5 * mm, lx, d.y + 4 * mm + 6.5 * mm)
    c.line(lx, d.y + 4 * mm + 6.5 * mm, lx, top - 6.5 * mm)
    c.line(lx, top - 6.5 * mm, bx - 1, top - 6.5 * mm)
    p = c.beginPath(); p.moveTo(bx, top - 6.5 * mm); p.lineTo(bx - 3.2, top - 6.5 * mm + 2); p.lineTo(bx - 3.2, top - 6.5 * mm - 2); p.close()
    c.setFillColor(TEXT_3); c.drawPath(p, stroke=0, fill=1)
    c.saveState(); c.translate(lx - 1.5 * mm, (top + d.y) / 2); c.rotate(90)
    c.setFont('Mono', 6); c.setFillColor(TEXT_3); c.drawCentredString(0, 0, 'AND AGAIN'); c.restoreState()
    d.y -= 4 * mm
    d.label('Driven by · ' + want.replace('to be ', 'to be ') if want else 'Driven by', MAR, d.y, TEXT_2); d.y -= 6 * mm
    d.y = d.text(a.get('loopNote', ''), MAR, d.y, TW, 'Geist', 10, TEXT, 15) - 6 * mm

    d.need(40 * mm)
    d.label('What it protects you from', MAR, d.y); d.y -= 5.5 * mm
    d.y = d.text(a.get('protection', ''), MAR, d.y, TW, 'Geist', 10, TEXT, 15) - 6 * mm
    belief = (a.get('belief') or '').strip().strip('"“”')
    if belief:
        hh = d.h('“' + belief + '”', 'GeistMed', 12, TW - 12 * mm, 16.5) + 24 * mm
        d.need(hh)
        c.setFillColor(STONE); c.rect(MAR, d.y - hh, TW, hh, fill=1, stroke=0)
        d.label('A belief that would make this pattern make sense', MAR + 6 * mm, d.y - 6 * mm, TEXT_2, 6.5)
        yy = d.text('“' + belief + '”', MAR + 6 * mm, d.y - 13 * mm, TW - 12 * mm, 'GeistMed', 12, TEXT, 16.5) - 2 * mm
        d.text('Check whether it is true. And whether it has always been true.', MAR + 6 * mm, yy, TW - 12 * mm, 'Geist', 8.5, TEXT_2, 12)
        d.y -= hh + 7 * mm
    d.need(16 * mm)
    d.y = d.text('Seeing the loop is the first half. The second half is a different morning, repeated. '
                 'The last page shows the practice I built for that.', MAR, d.y, TW, 'Geist', 8.5, TEXT_3, 12.5) - 4 * mm
    if needs_care(answers):
        d.need(d.h(CARE, 'Geist', 8.5, TW - 8 * mm, 12.5) + 10 * mm)
        d.rule(MAR, d.y, TW); d.y -= 6 * mm
        d.y = d.text(CARE, MAR, d.y, TW, 'Geist', 8.5, TEXT_2, 12.5) - 4 * mm

    # ============ 04 Contradictions ============
    d.section('04', 'Where your answers disagree', 'Two of your answers that cannot both be fully lived at once.')
    for ct in (a.get('contradictions') or [])[:3]:
        A, B = ct.get('a', {}), ct.get('b', {})
        qa, qb = '“' + A.get('quote', '') + '”', '“' + B.get('quote', '') + '”'
        ha = d.h(qa, 'GeistMed', 10.5, TW - 10 * mm, 14.5); hb = d.h(qb, 'GeistMed', 10.5, TW - 10 * mm, 14.5)
        mh = d.h(ct.get('meaning', ''), 'GeistMed', 11, TW, 15.5)
        total = ha + hb + mh + 42 * mm
        d.need(total)
        for Q, qt, hq in [(A, qa, ha), (B, qb, hb)]:
            box = hq + 12 * mm
            c.setFillColor(STONE); c.rect(MAR, d.y - box, TW, box, fill=1, stroke=0)
            d.label('You said · ' + QLABEL.get(Q.get('q', ''), ''), MAR + 5 * mm, d.y - 5 * mm, TEXT_2, 6.5)
            d.text(qt, MAR + 5 * mm, d.y - 10.5 * mm, TW - 10 * mm, 'GeistMed', 10.5, TEXT, 14.5)
            d.y -= box
            if Q is A:
                d.label('and', W / 2, d.y - 4.2 * mm, TEXT_3, 7, center=True); d.y -= 7 * mm
        d.y -= 5 * mm
        d.y = d.text(ct.get('meaning', ''), MAR, d.y, TW, 'GeistMed', 11, TEXT, 15.5) - 10 * mm
    cost = a.get('cost', '')
    if cost:
        hh = d.h(cost, 'Geist', 12.5, TW, 17.5) + 14 * mm
        d.need(hh)
        c.setStrokeColor(TEXT); c.setLineWidth(2); c.line(MAR, d.y, MAR + TW, d.y)
        d.label('What it costs you', MAR, d.y - 6 * mm)
        d.y = d.text(cost, MAR, d.y - 13 * mm, TW, 'Geist', 12.5, TEXT, 17.5) - 4 * mm

    # ============ 05 Questions ============
    d.section('05', 'Questions worth answering', 'Write the answers by hand, in one notebook. Not in your head. Write until you surprise yourself.', fresh=False, room=85 * mm)
    for i, q in enumerate((a.get('questions') or [])[:5]):
        qh = d.h(q, 'GeistMed', 11, TW - 9 * mm, 15.5)
        d.need(qh + 9 * mm)
        c.setFont('Mono', 7.5); c.setFillColor(TEXT_3); c.drawString(MAR, d.y + 0.5, f'{i+1:02d}')
        d.y = d.text(q, MAR + 9 * mm, d.y, TW - 9 * mm, 'GeistMed', 11, TEXT, 15.5) - 4 * mm
        d.rule(MAR + 9 * mm, d.y, TW - 9 * mm, RULE, 0.4); d.y -= 6.5 * mm

    # ============ 06 Experiments ============
    exps = list((a.get('experiments') or [])[:2])
    q19 = (answers.get('q19') or '').strip() or (answers.get('q11') or '').strip()
    exps.append({'title': 'Write one morning from the future',
                 'detail': (f'Tomorrow, before your phone, write one ordinary day from the life you described '
                            f'(“{short_quote(q19)}”) as if you already lived it. Then write one thing that person would do today. '
                            'Do it. Fifteen minutes.') if q19 else
                           'Tomorrow, before your phone, write one ordinary day from the life you want as if you already lived it. '
                           'Then write one thing that person would do today. Do it. Fifteen minutes.'})
    d.section('06', 'Try this week', 'Three small experiments. Tick them off.')
    for j, e in enumerate(exps):
        th = d.h(e.get('title', ''), 'GeistMed', 11, TW - 18 * mm, 15); dh = d.h(e.get('detail', ''), 'Geist', 10, TW - 18 * mm, 14.5)
        eh = th + dh + 12 * mm
        d.need(eh + 4 * mm)
        c.setStrokeColor(TEXT); c.setLineWidth(0.6); c.rect(MAR, d.y - eh, TW, eh, fill=0, stroke=1)
        c.rect(MAR + 5 * mm, d.y - 8.5 * mm, 3.2 * mm, 3.2 * mm, fill=0, stroke=1)
        d.label(f'0{j+1}', W - MAR - 5 * mm, d.y - 7.5 * mm, right=True, s=6.5)
        yy = d.text(e.get('title', ''), MAR + 12 * mm, d.y - 7.5 * mm, TW - 18 * mm, 'GeistMed', 11, TEXT, 15) - 1.5 * mm
        d.text(e.get('detail', ''), MAR + 12 * mm, yy, TW - 18 * mm, 'Geist', 10, TEXT_2, 14.5)
        d.y -= eh + 5 * mm

    # ============ 07 Where this leads (dark) ============
    d.page(dark=True)
    d.label('07', MAR, d.y); d.rule(MAR + 7 * mm, d.y + 1.2, 20 * mm)
    d.y -= 9 * mm
    d.y = d.text('Where this leads', MAR, d.y, TW, 'GeistMed', 17, ON_INK, 21) - 3 * mm
    d.y = d.text(a.get('bridge', ''), MAR, d.y, TW, 'GeistMed', 12, ON_INK, 16.5) - 4 * mm
    d.y = d.text('Understanding the pattern is the easy part. The hard part is a different morning, sixty times in a row. '
                 'That is what the Double-Entry Protocol is for.', MAR, d.y, TW, 'Geist', 9.5, ON_INK_2, 14) - 4 * mm
    for lbl, txt in [('Morning · 15 minutes', 'Write one specific day from your future as if you already lived it. Then what that person would do today. A few minutes of mental rehearsal.'),
                     ('During the day', 'A running record of evidence that the future you wrote is starting to show up.'),
                     ('Evening', 'A short review.')]:
        d.rule(MAR, d.y, TW); d.y -= 4.5 * mm
        d.label(lbl, MAR, d.y, ON_INK_3, 6.5); d.y -= 4.5 * mm
        d.y = d.text(txt, MAR, d.y, TW, 'Geist', 9, ON_INK, 12.5) - 2 * mm
    d.rule(MAR, d.y, TW); d.y -= 5 * mm
    d.y = d.text('One journal, written from both ends. Six modules. Self-directed. No calls.', MAR, d.y, TW, 'Geist', 9, ON_INK_2, 12.5) - 2.5 * mm
    d.label('$247 · One time · 60 days', MAR, d.y, ON_INK_2, 7); d.y -= 7 * mm
    bh = 11 * mm
    c.setFillColor(ON_INK); c.rect(MAR, d.y - bh, TW, bh, fill=1, stroke=0)
    c.setFont('Mono', 8.5); c.setFillColor(INK); c.drawCentredString(W / 2, d.y - bh / 2 - 3, 'SEE THE PROTOCOL  ↗')
    c.linkURL(PROTOCOL_URL, (MAR, d.y - bh, MAR + TW, d.y), relative=0)
    d.y -= bh + 3.5 * mm
    d.label('60days.benoitmalige.com', W / 2, d.y, ON_INK_3, 6.5, center=True)
    c.linkURL(PROTOCOL_URL, (MAR, d.y - 2, MAR + TW, d.y + 8), relative=0)
    d.y -= 7 * mm
    d.y = d.text("If this report named something true, you don't need to decide anything today. Start with tomorrow morning. "
                 "If you want a structure for the next fifty-nine, it's here.", MAR, d.y, TW, 'Geist', 9, ON_INK_2, 13) - 2 * mm
    c.setFont('GeistMed', 10); c.setFillColor(ON_INK); c.drawString(MAR, d.y - 1 * mm, 'Benoit')

    d.save()


if __name__ == '__main__':
    ans, an = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
    generate(ans, an, sys.argv[3]); print('PDF saved: ' + sys.argv[3])
