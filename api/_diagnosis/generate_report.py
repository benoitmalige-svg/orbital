"""Identity Diagnosis PDF (v3), styled like benoitmalige.com.

generate(answers, analysis, path)
  answers:  {'name', 'q1'..'q20'}  exactly what they submitted
  analysis: JSON written by the model (see prompt.py)
The misalignment map comes from scoring.py (fixed formula), never from the model.
"""
from reportlab.lib.pagesizes import A4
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
ON_INK, ON_INK_2, ON_INK_3, RULE_INK = HexColor('#F2F0EB'), HexColor('#A7A49D'), HexColor('#6F6C66'), HexColor('#2E2E2C')
TEXT, TEXT_2, TEXT_3, RULE, STONE = HexColor('#191919'), HexColor('#555555'), HexColor('#8A8A8A'), HexColor('#D8D6D1'), HexColor('#ECE9E3')
FAINT = HexColor('#BDBAB3')

PROTOCOL_URL = 'https://60days.benoitmalige.com/'
W, H = A4
MAR = 18 * mm
TW = W - 2 * MAR
TOP = H - 27 * mm
BOTTOM = 24 * mm

WANTS = ['to be loved', 'to be enough', 'to be free', 'to be seen', 'to be safe', 'to be at peace', 'to be yourself', 'to belong']

SCALES = [
    ('q1',  'Should feel happier', ['Never', 'Sometimes', 'Often', 'Almost every day']),
    ('q3',  'Work kept without money', ['All of it', 'About half', 'Maybe less than 20%', 'None. I would burn it all down.']),
    ('q5',  'Daily energy', ['Focused and free', 'Efficient but tense', 'Productive but drained', 'Running on autopilot']),
    ('q6',  'Right after a goal', ['Pride that lasts', 'Relief that it’s over', 'Immediate pressure to set the next one', 'Nothing. Just the next checkbox']),
    ('q15', 'Readiness to rebuild', ['Just thinking about it', 'Gathering courage', 'Ready to act', 'Already in motion']),
]
QLABEL = {'q1': 'Happier', 'q2': 'When you stop', 'q3': 'Money', 'q4': 'Drive', 'q5': 'Energy', 'q6': 'After a goal',
          'q7': 'Chasing', 'q8': 'Truer', 'q9': 'What stops you', 'q10': 'Mirror', 'q11': 'Rebuild', 'q12': 'Rebuild feels',
          'q13': 'Bottleneck', 'q14': 'Winning', 'q15': 'Readiness', 'q16': 'Looking back', 'q17': 'Closer truth',
          'q18': 'Age 20', 'q19': 'One year', 'q20': 'Hurts more'}

NOTE = [
    "I can't read every answer myself. I'd like to, but I'd rather be honest with you than pretend.",
    "What I can share is the shortcut I use on myself. Patterns are patterns. People want very few things, and the "
    "same few things drive most of what we chase. When you put your own answers side by side, you can see which one is "
    "driving yours, and where your answers disagree with each other.",
    "That's what this report does. I hope it's as useful to you as it has been to me.",
]
HOW = [
    ('Your answers only', 'Your 20 answers and nothing else. No profile, no outside data.'),
    ('A fixed formula', 'The misalignment map weighs each multiple-choice answer on a fixed scale, per section of the '
     'questionnaire. The same answers always give the same map.'),
    ('Your exact words', 'Every quote is checked word for word against what you wrote before the report is made.'),
    ('Written by AI, with rules', 'An AI model reads the pattern and writes the text, following rules I set: no invented '
     'facts or numbers, no diagnosis, nothing about you that you did not write.'),
]
DISC = ("A reflective tool for personal insight only. Not a clinical assessment, psychological evaluation, or substitute "
        "for professional care, and not medical, psychiatric, therapeutic or legal advice. Benoit Malige and The Second Life "
        "are not licensed mental health professionals. If you are in distress or crisis, contact a qualified provider or a "
        "crisis helpline immediately.")


def norm(s):
    s = (s or '').lower().replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s\']', ' ', s)).strip()

def quote_ok(answers, q, quote):
    return bool(quote) and norm(quote) in norm(answers.get(q, ''))


class Doc:
    def __init__(self, path, name):
        self.c = canvas.Canvas(path, pagesize=A4)
        self.c.setTitle('Identity Diagnosis'); self.c.setAuthor('Benoit Malige')
        self.name, self.n, self.y, self.dark, self.title = name, 0, TOP, False, ''

    def lines(self, t, f, s, w): return simpleSplit(t or '', f, s, w)
    def h(self, t, f, s, w, ld): return len(self.lines(t, f, s, w)) * ld
    def text(self, t, x, y, w, f='Geist', s=9, col=TEXT, ld=None):
        ld = ld or s * 1.5; c = self.c; c.setFont(f, s); c.setFillColor(col)
        for ln in self.lines(t, f, s, w):
            c.drawString(x, y, ln); y -= ld
        return y
    def label(self, t, x, y, col=None, s=6, right=False, center=False):
        c = self.c; c.setFont('Mono', s); c.setFillColor(col or (ON_INK_3 if self.dark else TEXT_3))
        t = t.upper()
        if right: c.drawRightString(x, y, t)
        elif center: c.drawCentredString(x, y, t)
        else: c.drawString(x, y, t)
    def rule(self, x, y, w, col=None, t=0.4):
        c = self.c; c.setStrokeColor(col or (RULE_INK if self.dark else RULE)); c.setLineWidth(t); c.line(x, y, x + w, y)

    def new_page(self, dark=False):
        if self.n: self.footer(); self.c.showPage()
        self.n += 1; self.dark = dark
        self.c.setFillColor(INK if dark else PAPER); self.c.rect(0, 0, W, H, fill=1, stroke=0)
        self.label('The Second Life · Identity Diagnosis', MAR, H - 12 * mm)
        self.label(self.name + (' · ' + self.title if self.title else ''), W - MAR, H - 12 * mm, right=True)
        self.y = TOP
    def footer(self):
        self.rule(MAR, 15 * mm, TW)
        self.label('Confidential · For personal reflection', MAR, 10.5 * mm, s=5.5)
        self.label('benoitmalige.com · ' + str(self.n), W - MAR, 10.5 * mm, s=5.5, right=True)
    def need(self, h):
        if self.y - h < BOTTOM: self.new_page()
    def section(self, num, title, first=20 * mm, intro=None):
        self.title = title
        self.need(14 * mm + first)
        self.label(num, MAR, self.y); self.rule(MAR + 6 * mm, self.y + 1, 24 * mm)
        self.y -= 7 * mm
        self.c.setFont('GeistMed', 12.5); self.c.setFillColor(TEXT); self.c.drawString(MAR, self.y, title)
        self.y -= 6 * mm
        if intro:
            self.y = self.text(intro, MAR, self.y, TW * 0.8, 'Geist', 8, TEXT_3, 12) - 3 * mm
        else:
            self.y -= 1 * mm
    def save(self):
        self.footer(); self.c.save()


def radar(c, cx, cy, R, sc):
    angles = [90, 0, 270, 180]
    def pt(a, r): return cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))
    for pct in (25, 50, 75, 100):
        ps = [pt(a, R * pct / 100) for a in angles]
        p = c.beginPath(); p.moveTo(*ps[0]); [p.lineTo(*q) for q in ps[1:]]; p.close()
        c.setStrokeColor(RULE); c.setLineWidth(0.4); c.drawPath(p, stroke=1, fill=0)
    for a in angles:
        c.setStrokeColor(RULE); c.line(cx, cy, *pt(a, R))
    vals = [sc[k]['misalignment'] or 0 for k in ORDER]
    ps = [pt(a, R * v / 100) for a, v in zip(angles, vals)]
    p = c.beginPath(); p.moveTo(*ps[0]); [p.lineTo(*q) for q in ps[1:]]; p.close()
    c.setFillColor(HexColor('#DCD8D0')); c.setStrokeColor(TEXT); c.setLineWidth(1); c.drawPath(p, stroke=1, fill=1)
    for q in ps:
        c.setFillColor(TEXT); c.circle(q[0], q[1], 1.6, fill=1, stroke=0)
    names = [sc[k]['label'] for k in ORDER]
    offs = [(0, 5), (6, -1), (0, -9), (-6, -1)]
    for a, nm, v, (dx, dy) in zip(angles, names, vals, offs):
        x, y = pt(a, R)
        c.setFont('Mono', 5.5); c.setFillColor(TEXT_3)
        txt = f'{nm.upper()} {v}%'
        if dx > 0: c.drawString(x + dx, y + dy, txt)
        elif dx < 0: c.drawRightString(x + dx, y + dy, txt)
        else: c.drawCentredString(x, y + dy, txt)
    c.setFont('Mono', 5); c.setFillColor(TEXT_3); c.drawCentredString(cx, cy - R - 26, 'FURTHER OUT = MORE MISALIGNED')


def loop_diagram(c, cx, cy, rx, ry, loop, want):
    """Four nodes on an oval, clockwise arrows, the core want in the middle."""
    nodes = [('Sets it off', loop.get('trigger', '')), ('You feel', loop.get('feeling', '')),
             ('You do', loop.get('move', '')), ('It gets you', loop.get('result', ''))]
    angles = [90, 0, 270, 180]
    c.setStrokeColor(FAINT); c.setLineWidth(0.7); c.ellipse(cx - rx, cy - ry, cx + rx, cy + ry, fill=0, stroke=1)
    for a in (45, -45, -135, 135):
        t = math.radians(a)
        x, y = cx + rx * math.cos(t), cy + ry * math.sin(t)
        tx, ty = rx * math.sin(t), -ry * math.cos(t)   # clockwise tangent
        L = math.hypot(tx, ty); tx, ty = tx / L, ty / L
        nx, ny = -ty, tx
        p = c.beginPath()
        p.moveTo(x + tx * 3.4, y + ty * 3.4)
        p.lineTo(x - tx * 2 + nx * 2.3, y - ty * 2 + ny * 2.3)
        p.lineTo(x - tx * 2 - nx * 2.3, y - ty * 2 - ny * 2.3); p.close()
        c.setFillColor(TEXT_2); c.drawPath(p, stroke=0, fill=1)
    bw, bh = 44 * mm, 15 * mm
    for (lbl, val), a in zip(nodes, angles):
        x, y = cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a))
        c.setFillColor(PAPER); c.setStrokeColor(TEXT); c.setLineWidth(0.7)
        c.rect(x - bw / 2, y - bh / 2, bw, bh, fill=1, stroke=1)
        c.setFont('Mono', 5.5); c.setFillColor(TEXT_3); c.drawString(x - bw / 2 + 3 * mm, y + bh / 2 - 4.2 * mm, lbl.upper())
        ls = simpleSplit(val, 'GeistMed', 8, bw - 6 * mm)[:2]
        c.setFont('GeistMed', 8); c.setFillColor(TEXT)
        for i, ln in enumerate(ls):
            c.drawString(x - bw / 2 + 3 * mm, y + bh / 2 - 8.6 * mm - i * 10, ln)
    c.setFillColor(INK); c.circle(cx, cy, 12 * mm, fill=1, stroke=0)
    c.setFont('Mono', 5); c.setFillColor(ON_INK_3); c.drawCentredString(cx, cy + 3.5 * mm, 'DRIVEN BY')
    ls = simpleSplit(want, 'GeistMed', 8.5, 20 * mm)
    c.setFont('GeistMed', 8.5); c.setFillColor(ON_INK)
    for i, ln in enumerate(ls[:2]):
        c.drawCentredString(cx, cy - 1 * mm - i * 10.5, ln)


def generate(answers, a, path):
    name = (a.get('firstName') or answers.get('name') or 'You').strip()
    sc = score(answers)
    d = Doc(path, name); c = d.c
    today = datetime.now(ZoneInfo('America/Cancun')).strftime('%B %-d, %Y')
    lo, hi = sc['range'] or (0, 0)

    # ===================== Cover =====================
    d.new_page(dark=True)
    y = H - 36 * mm
    d.label('Prepared for', MAR, y); y -= 7 * mm
    c.setFont('GeistMed', 20); c.setFillColor(ON_INK); c.drawString(MAR, y, name)
    d.label(today, W - MAR, y + 1, right=True); y -= 18 * mm

    d.label('Misalignment, from your answers', MAR, y); y -= 15 * mm
    c.setFont('GeistMed', 46); c.setFillColor(ON_INK); c.drawString(MAR - 1, y, f'{lo}–{hi}%')
    by = y + 12 * mm
    bx, bw = MAR + 98 * mm, TW - 98 * mm
    for k in ORDER:
        v = sc[k]['misalignment'] or 0
        d.label(sc[k]['label'], bx, by)
        d.label(f'{v}%', bx + bw, by, right=True)
        by -= 3 * mm
        c.setFillColor(RULE_INK); c.rect(bx, by, bw, 1.3, fill=1, stroke=0)
        c.setFillColor(ON_INK); c.rect(bx, by, bw * v / 100, 1.3, fill=1, stroke=0)
        by -= 4.5 * mm
    y -= 26 * mm
    y = d.text(a.get('headline', ''), MAR, y, TW * 0.92, 'GeistMed', 17, ON_INK, 23) - 6 * mm
    y = d.text(a.get('shortVersion', ''), MAR, y, TW * 0.86, 'Geist', 9.5, ON_INK_2, 15) - 12 * mm

    d.rule(MAR, y, TW); y -= 8 * mm
    d.label('A note from Benoit', MAR, y); y -= 6 * mm
    for para in NOTE:
        y = d.text(para, MAR, y, TW * 0.74, 'Geist', 8.5, ON_INK_2, 13) - 3 * mm
    c.setFont('GeistMed', 8.5); c.setFillColor(ON_INK); c.drawString(MAR, y - 1 * mm, 'Benoit')

    # ===================== 01 Map =====================
    d.new_page()
    d.section('01', 'Your misalignment map', 90 * mm,
              'Four sections of the questionnaire, each scored from your multiple-choice answers with a fixed formula. '
              'Further out means a bigger gap between how you live and what your answers say you want.')
    top = d.y
    radar(c, MAR + 31 * mm, top - 33 * mm, 21 * mm, sc)
    rx, rw = MAR + 80 * mm, TW - 80 * mm
    yy = top - 2 * mm
    for k in ORDER:
        v = sc[k]['misalignment'] or 0
        c.setFont('GeistMed', 9.5); c.setFillColor(TEXT); c.drawString(rx, yy, sc[k]['label'])
        c.drawRightString(rx + rw, yy, f'{v}%')
        c.setFont('Geist', 6.5); c.setFillColor(TEXT_3); c.drawString(rx + 22 * mm, yy, sc[k]['question'])
        yy -= 3.2 * mm
        c.setFillColor(RULE); c.rect(rx, yy, rw, 1.3, fill=1, stroke=0)
        c.setFillColor(TEXT); c.rect(rx, yy, rw * v / 100, 1.3, fill=1, stroke=0)
        yy -= 4.6 * mm
        yy = d.text((a.get('axes') or {}).get(k, ''), rx, yy, rw, 'Geist', 8, TEXT_2, 11.5) - 4 * mm
    d.y = min(yy, top - 78 * mm) - 6 * mm

    d.label('Where you placed yourself', MAR, d.y); d.y -= 6 * mm
    colw = (TW - 10 * mm) / 2
    for i, (q, lbl, opts) in enumerate(SCALES):
        col, row = i % 2, i // 2
        x = MAR + col * (colw + 10 * mm)
        ty = d.y - row * 17 * mm
        ans = norm(answers.get(q, ''))
        idx = next((j for j, o in enumerate(opts) if norm(o) == ans or (ans and norm(o).startswith(ans[:14]))), None)
        d.label(lbl, x, ty)
        ly = ty - 7.5 * mm
        d.rule(x, ly, colw, RULE, 0.7)
        xs = [x + colw * j / 3 for j in range(4)]
        for j, px in enumerate(xs):
            on = j == idx
            c.setFillColor(TEXT if on else PAPER); c.setStrokeColor(TEXT if on else FAINT); c.setLineWidth(0.7)
            c.circle(px, ly, 2.6 if on else 1.7, fill=1, stroke=1)
        c.setFont('Geist', 6); c.setFillColor(TEXT_3)
        if idx != 0: c.drawString(xs[0], ly - 4.2 * mm, opts[0][:28])
        if idx != 3: c.drawRightString(xs[3], ly - 4.2 * mm, opts[3][:30])
        if idx is not None:
            c.setFont('GeistMed', 7.5); c.setFillColor(TEXT)
            t = opts[idx]
            if idx == 0: c.drawString(xs[0], ly + 2.8 * mm, t)
            elif idx == 3: c.drawRightString(xs[3], ly + 2.8 * mm, t)
            else: c.drawCentredString(xs[idx], ly + 2.8 * mm, t)
    d.y -= 3 * 17 * mm - 2 * mm

    # ===================== 02 Core want =====================
    want = (a.get('coreWant') or '').strip().lower()
    d.section('02', 'What your answers keep circling', 60 * mm,
              'People want very few things, and the same few drive most of what we chase and react to. '
              'This is the one your answers point to most.')
    cw = (TW - 7 * 2.5 * mm) / 8
    for i, wnt in enumerate(WANTS):
        x = MAR + i * (cw + 2.5 * mm)
        on = wnt == want
        c.setFillColor(INK if on else PAPER); c.setStrokeColor(INK if on else FAINT); c.setLineWidth(0.6)
        c.rect(x, d.y - 9 * mm, cw, 9 * mm, fill=1, stroke=1)
        c.setFont('GeistMed' if on else 'Geist', 7); c.setFillColor(ON_INK if on else TEXT_3)
        c.drawCentredString(x + cw / 2, d.y - 5.6 * mm, wnt.replace('to be ', '').replace('to ', '').capitalize())
    d.y -= 15 * mm
    d.y = d.text(a.get('coreWantWhy', ''), MAR, d.y, TW * 0.9, 'GeistMed', 10, TEXT, 15) - 5 * mm
    evs = (a.get('evidence') or [])[:3]
    d.need(5 * mm + sum(d.h('“' + e.get('quote', '') + '”', 'Geist', 8.5, TW - 28 * mm, 12.5) + 3 * mm for e in evs))
    d.label('The evidence, in your words', MAR, d.y); d.y -= 5 * mm
    for ev in evs:
        t = '“' + ev.get('quote', '') + '”'
        d.label(QLABEL.get(ev.get('q', ''), ''), MAR, d.y)
        d.y = d.text(t, MAR + 28 * mm, d.y, TW - 28 * mm, 'Geist', 8.5, TEXT, 12.5) - 3 * mm

    # ===================== 03 Loop =====================
    d.y -= 4 * mm
    d.section('03', 'The loop it creates', 85 * mm,
              'What keeps the pattern running day to day, built from your answers.')
    lcy = d.y - 36 * mm
    loop_diagram(c, W / 2, lcy, 56 * mm, 27 * mm, a.get('loop') or {}, want.capitalize() if want else '')
    d.y = lcy - 27 * mm - 14 * mm
    d.y = d.text(a.get('loopNote', ''), MAR, d.y, TW * 0.9, 'Geist', 9, TEXT_2, 14) - 8 * mm

    # ===================== 04 Contradictions =====================
    d.section('04', 'Where your answers disagree', 40 * mm)
    cw2 = (TW - 12 * mm) / 2
    for ct in (a.get('contradictions') or [])[:3]:
        A, B = ct.get('a', {}), ct.get('b', {})
        qa, qb = '“' + A.get('quote', '') + '”', '“' + B.get('quote', '') + '”'
        box = max(d.h(qa, 'GeistMed', 9, cw2 - 8 * mm, 13), d.h(qb, 'GeistMed', 9, cw2 - 8 * mm, 13)) + 12 * mm
        mh = d.h(ct.get('meaning', ''), 'Geist', 8.5, TW, 12.5)
        d.need(box + mh + 10 * mm)
        top = d.y
        for j, (Q, qt) in enumerate([(A, qa), (B, qb)]):
            x = MAR + j * (cw2 + 12 * mm)
            c.setFillColor(STONE); c.rect(x, top - box, cw2, box, fill=1, stroke=0)
            d.label('You said · ' + QLABEL.get(Q.get('q', ''), ''), x + 4 * mm, top - 5 * mm, TEXT_2)
            d.text(qt, x + 4 * mm, top - 10 * mm, cw2 - 8 * mm, 'GeistMed', 9, TEXT, 13)
        mx = MAR + cw2 + 6 * mm
        c.setStrokeColor(TEXT); c.setLineWidth(0.7); c.setFillColor(PAPER)
        c.circle(mx, top - box / 2, 2.8 * mm, fill=1, stroke=1)
        c.setFont('Mono', 5.5); c.setFillColor(TEXT); c.drawCentredString(mx, top - box / 2 - 2, 'VS')
        d.y = top - box - 5 * mm
        d.y = d.text(ct.get('meaning', ''), MAR, d.y, TW, 'Geist', 8.5, TEXT_2, 12.5) - 7 * mm
    cost = a.get('cost', '')
    if cost:
        hh = d.h(cost, 'Geist', 9, TW - 16 * mm, 14) + 14 * mm
        d.need(hh)
        c.setFillColor(INK); c.rect(MAR, d.y - hh + 4 * mm, TW, hh, fill=1, stroke=0)
        d.label('What it’s costing you', MAR + 8 * mm, d.y - 3 * mm, ON_INK_3)
        d.text(cost, MAR + 8 * mm, d.y - 9 * mm, TW - 16 * mm, 'Geist', 9, ON_INK, 14)
        d.y -= hh + 6 * mm

    # ===================== 05 Questions =====================
    qs = (a.get('questions') or [])[:5]
    d.section('05', 'Questions worth answering', 50 * mm, 'On paper, not in your head. Write until you surprise yourself.')
    for i, q in enumerate(qs):
        qh = d.h(q, 'GeistMed', 9.5, TW - 10 * mm, 14)
        d.need(qh + 15 * mm)
        c.setFont('Mono', 7); c.setFillColor(TEXT_3); c.drawString(MAR, d.y, f'{i+1:02d}')
        d.y = d.text(q, MAR + 10 * mm, d.y, TW - 10 * mm, 'GeistMed', 9.5, TEXT, 14) - 1 * mm
        for _ in range(2):
            d.y -= 6 * mm; d.rule(MAR + 10 * mm, d.y, TW - 10 * mm, RULE, 0.35)
        d.y -= 6 * mm

    # ===================== 06 Try =====================
    exps = (a.get('experiments') or [])[:3]
    ew = (TW - 2 * 5 * mm) / 3
    eh = max([d.h(e.get('detail', ''), 'Geist', 8, ew - 8 * mm, 12) + d.h(e.get('title', ''), 'GeistMed', 9.5, ew - 8 * mm, 13) for e in exps] + [0]) + 16 * mm
    d.section('06', 'Three things to try this week', eh)
    for j, e in enumerate(exps):
        x = MAR + j * (ew + 5 * mm)
        c.setStrokeColor(TEXT); c.setLineWidth(0.6); c.rect(x, d.y - eh, ew, eh, fill=0, stroke=1)
        d.label(f'0{j+1}', x + 4 * mm, d.y - 5.5 * mm)
        yy = d.text(e.get('title', ''), x + 4 * mm, d.y - 11 * mm, ew - 8 * mm, 'GeistMed', 9.5, TEXT, 13) - 1.5 * mm
        d.text(e.get('detail', ''), x + 4 * mm, yy, ew - 8 * mm, 'Geist', 8, TEXT_2, 12)
    d.y -= eh + 10 * mm

    # ===================== 07 Next =====================
    bridge = a.get('bridge', '')
    bh = d.h(bridge, 'Geist', 9.5, TW - 16 * mm, 14.5) + 33 * mm
    d.section('07', 'Where this leads', bh)
    top = d.y + 2 * mm
    c.setFillColor(INK); c.rect(MAR, top - bh, TW, bh, fill=1, stroke=0)
    d.label('The Double-Entry Protocol', MAR + 8 * mm, top - 8 * mm, ON_INK_3)
    yy = d.text(bridge, MAR + 8 * mm, top - 14.5 * mm, TW - 16 * mm, 'Geist', 9.5, ON_INK, 14.5) - 5 * mm
    bw, bhh = 58 * mm, 8.5 * mm; bx, by = MAR + 8 * mm, yy - bhh + 3 * mm
    c.setStrokeColor(ON_INK); c.setLineWidth(0.7); c.rect(bx, by, bw, bhh, fill=0, stroke=1)
    c.setFont('Mono', 7); c.setFillColor(ON_INK); c.drawString(bx + 4 * mm, by + bhh / 2 - 2.3, 'SEE THE PROTOCOL  ↗')
    c.linkURL(PROTOCOL_URL, (bx, by, bx + bw, by + bhh), relative=0)
    d.label('60days.benoitmalige.com', bx + bw + 5 * mm, by + bhh / 2 - 2, ON_INK_3, 6.5)
    c.linkURL(PROTOCOL_URL, (bx + bw + 5 * mm, by, W - MAR - 8 * mm, by + bhh), relative=0)
    d.y = top - bh - 10 * mm

    # ===================== How it works + notice =====================
    hw = (TW - 3 * 5 * mm) / 4
    hh = max(d.h(b, 'Geist', 7, hw, 10.5) for _, b in HOW) + 12 * mm
    dh = d.h(DISC, 'Geist', 6.5, TW, 9.5) + 8 * mm
    d.need(hh + dh + 8 * mm)
    d.label('How this report works', MAR, d.y); d.y -= 5 * mm
    d.rule(MAR, d.y, TW)
    for j, (t, b) in enumerate(HOW):
        x = MAR + j * (hw + 5 * mm)
        c.setFont('GeistMed', 8); c.setFillColor(TEXT); c.drawString(x, d.y - 5 * mm, t)
        d.text(b, x, d.y - 9.5 * mm, hw, 'Geist', 7, TEXT_2, 10.5)
    d.y -= hh + 4 * mm
    d.label('Important notice', MAR, d.y); d.y -= 4.5 * mm
    d.text(DISC, MAR, d.y, TW, 'Geist', 6.5, TEXT_3, 9.5)
    d.save()


if __name__ == '__main__':
    ans, an = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
    generate(ans, an, sys.argv[3]); print('PDF saved: ' + sys.argv[3])
