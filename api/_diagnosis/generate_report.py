"""Identity Audit PDF (v3), styled like benoitmalige.com.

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

PROTOCOL_URL = 'https://thesecondlife.eden.so/protocol/?utm_source=diagnosis&utm_medium=pdf'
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
    ('q15', 'Readiness to rebuild', ['Already in motion', 'Ready to act', 'Gathering courage', 'Just thinking about it']),
]
QLABEL = {'q1': 'Q1 · Happier', 'q2': 'Q2 · When you stop', 'q3': 'Q3 · Money', 'q4': 'Q4 · Drive', 'q5': 'Q5 · Energy',
          'q6': 'Q6 · After a goal', 'q7': 'Q7 · Chasing', 'q8': 'Q8 · Truer', 'q9': 'Q9 · What stops you',
          'q10': 'Q10 · Mirror', 'q11': 'Q11 · Rebuild', 'q12': 'Q12 · Rebuild feels', 'q13': 'Q13 · Bottleneck',
          'q14': 'Q14 · Winning', 'q15': 'Q15 · Readiness', 'q16': 'Q16 · Looking back', 'q17': 'Q17 · Closer truth',
          'q18': 'Q18 · Age 20', 'q19': 'Q19 · One year', 'q20': 'Q20 · Hurts more'}

NOTE = [
    "These questions started as the ones I asked myself. They helped me see things about my life I couldn't see from the inside.",
    "The more I've worked with people, the more I've noticed the same contradictions showing up again and again. People want "
    "very few things, and the same few drive most of what we chase. Once you know what to look for, the pattern is usually right there in the answers.",
    "This report is generated from your answers, using what I've learned to look for. Think of it as a mirror built on "
    "everything I've observed. If you want to go deeper, the Double-Entry Protocol is a good place to start.",
]
HOW = [
    ('Your answers only', 'Your 20 answers and nothing else. No profile, no outside data.'),
    ('A fixed formula', 'The misalignment map weighs your multiple-choice answers on a fixed scale. The same answers '
     'always give the same map.'),
    ('Your exact words', 'Every quote is checked word for word against what you wrote. A quote that fails is left out.'),
    ('Built on my framework', 'The text is generated from your answers, following the patterns and rules I set: '
     'no invented facts or numbers, no diagnosis, and any guess is marked as one.'),
]
NOTE_DISCOVERY = NOTE[:2] + [
    "This report is generated from your answers, using what I've learned to look for. Think of it as a mirror built on "
    "everything I've observed. The last page points to a few things worth exploring next, chosen from what you wrote.",
]
EXPLORE_CLOSE = ("Read what's useful, skip what isn't. "
                 "If something in this report surprised you, reply to the email it came with and tell me.")
FORMAT_LABEL = {'video': 'Video', 'essay': 'Essay', 'book excerpt': 'Book excerpt', 'page': 'Library',
                'exercise': 'Exercise'}

MECH = ("Understanding the pattern is the easy part. The hard part is a different morning, sixty times in a row. "
        "That is what the Double-Entry Protocol is for.")
CLOSE = ("If this report named something true, you don't need to decide anything today. Start with tomorrow morning. "
         "If you want a structure for the next fifty-nine, it's here.")
CARE = ("One honest note. You told me you feel you should be happier almost every day, and that something feels empty. "
        "If that has been with you for a while, it's worth talking about with a doctor or a therapist too. "
        "This report can't see that, and it isn't a diagnosis. It's just the honest thing to say.")
DISC = ("A reflective tool for personal insight only. Not a clinical assessment, psychological evaluation, or substitute "
        "for professional care, and not medical, psychiatric, therapeutic or legal advice. Benoit Malige and The Second Life "
        "are not licensed mental health professionals. If you are in distress or crisis, contact a qualified provider or a "
        "crisis helpline immediately.")


def short_quote(t, words=14):
    w = (t or '').strip().split()
    return ' '.join(w[:words]).rstrip('.,;:') + ('…' if len(w) > words else '')

def needs_care(ans):
    a1, a2, a6 = norm(ans.get('q1')), norm(ans.get('q2')), norm(ans.get('q6'))
    return a1.startswith('almost every day') and (a2.startswith('emptiness') or a6.startswith('nothing'))


def norm(s):
    s = (s or '').lower().replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s\']', ' ', s)).strip()

def quote_ok(answers, q, quote):
    return bool(quote) and norm(quote) in norm(answers.get(q, ''))


class Doc:
    def __init__(self, path, name):
        self.c = canvas.Canvas(path, pagesize=A4)
        self.c.setTitle("Identity Audit"); self.c.setAuthor('Benoit Malige')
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
        self.label('The Second Life · Identity Audit', MAR, H - 12 * mm)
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
        txt = f'{nm.upper()} {v}'
        if dx > 0: c.drawString(x + dx, y + dy, txt)
        elif dx < 0: c.drawRightString(x + dx, y + dy, txt)
        else: c.drawCentredString(x, y + dy, txt)
    c.setFont('Mono', 5); c.setFillColor(TEXT_3); c.drawCentredString(cx, cy - R - 26, 'FURTHER OUT = MORE MISALIGNED')


def loop_diagram(c, cx, cy, rx, ry, loop, want):
    """Five nodes on an oval, clockwise arrows, the core want in the middle."""
    nodes = [('Sets it off', loop.get('trigger', '')), ('You feel', loop.get('feeling', '')),
             ('You do', loop.get('move', '')), ('It pays you', loop.get('payoff', loop.get('result', ''))),
             ('Then it costs', loop.get('cost', ''))]
    angles = [90, 18, -54, -126, 162]
    c.setStrokeColor(FAINT); c.setLineWidth(0.7); c.ellipse(cx - rx, cy - ry, cx + rx, cy + ry, fill=0, stroke=1)
    for a in (54, -18, -90, -162, 126):
        t = math.radians(a)
        x, y = cx + rx * math.cos(t), cy + ry * math.sin(t)
        tx, ty = rx * math.sin(t), -ry * math.cos(t)
        L = math.hypot(tx, ty); tx, ty = tx / L, ty / L
        nx, ny = -ty, tx
        p = c.beginPath()
        p.moveTo(x + tx * 3.6, y + ty * 3.6)
        p.lineTo(x - tx * 2.2 + nx * 2.5, y - ty * 2.2 + ny * 2.5)
        p.lineTo(x - tx * 2.2 - nx * 2.5, y - ty * 2.2 - ny * 2.5); p.close()
        c.setFillColor(TEXT_2); c.drawPath(p, stroke=0, fill=1)
    bw, bh = 40 * mm, 14 * mm
    for (lbl, val), a in zip(nodes, angles):
        x, y = cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a))
        c.setFillColor(PAPER); c.setStrokeColor(TEXT); c.setLineWidth(0.7)
        c.rect(x - bw / 2, y - bh / 2, bw, bh, fill=1, stroke=1)
        c.setFont('Mono', 5.5); c.setFillColor(TEXT_3); c.drawString(x - bw / 2 + 3 * mm, y + bh / 2 - 4 * mm, lbl.upper())
        ls = simpleSplit(val, 'GeistMed', 7.8, bw - 6 * mm)[:2]
        c.setFont('GeistMed', 7.8); c.setFillColor(TEXT)
        for i, ln in enumerate(ls):
            c.drawString(x - bw / 2 + 3 * mm, y + bh / 2 - 8 * mm - i * 9.5, ln)
    c.setFillColor(INK); c.circle(cx, cy, 12 * mm, fill=1, stroke=0)
    c.setFont('Mono', 5); c.setFillColor(HexColor('#8C8A85')); c.drawCentredString(cx, cy + 3.5 * mm, 'DRIVEN BY')
    ls = simpleSplit(want, 'GeistMed', 8.5, 20 * mm)
    c.setFont('GeistMed', 8.5); c.setFillColor(ON_INK)
    for i, ln in enumerate(ls[:2]):
        c.drawCentredString(cx, cy - 1 * mm - i * 10.5, ln)


def generate(answers, a, path):
    name = (a.get('firstName') or answers.get('name') or 'You').strip().split(' ')[0]
    sc = score(answers)
    d = Doc(path, name); c = d.c
    today = datetime.now(ZoneInfo('America/Cancun')).strftime('%B %-d, %Y')

    # ===================== Cover =====================
    d.new_page(dark=True)
    y = H - 36 * mm
    d.label('Prepared for', MAR, y); y -= 7 * mm
    c.setFont('GeistMed', 20); c.setFillColor(ON_INK); c.drawString(MAR, y, name)
    d.label(today, W - MAR, y + 1, right=True); y -= 18 * mm

    d.label(f"Misalignment · 0–100 · from {sc['used']} of your answers", MAR, y); y -= 15 * mm
    c.setFont('GeistMed', 46); c.setFillColor(ON_INK); c.drawString(MAR - 1, y, str(sc['overall']))
    by = y + 12 * mm
    bx, bw = MAR + 98 * mm, TW - 98 * mm
    for k in ORDER:
        v = sc[k]['misalignment'] or 0
        d.label(sc[k]['label'], bx, by)
        d.label(str(v), bx + bw, by, right=True)
        by -= 3 * mm
        c.setFillColor(RULE_INK); c.rect(bx, by, bw, 1.3, fill=1, stroke=0)
        c.setFillColor(ON_INK); c.rect(bx, by, bw * v / 100, 1.3, fill=1, stroke=0)
        by -= 4.5 * mm
    y -= 26 * mm
    y = d.text(a.get('headline', ''), MAR, y, TW * 0.92, 'GeistMed', 17, ON_INK, 23) - 6 * mm
    y = d.text(a.get('shortVersion', ''), MAR, y, TW * 0.86, 'Geist', 9.5, ON_INK_2, 15) - 12 * mm

    d.rule(MAR, y, TW); y -= 8 * mm
    d.label('A note from Benoit', MAR, y); y -= 6 * mm
    discovery = a.get('journey') == 'discovery'
    for para in (NOTE_DISCOVERY if discovery else NOTE):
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
        c.drawRightString(rx + rw, yy, str(v))
        c.setFont('Mono', 5.5); c.setFillColor(TEXT_3); c.drawString(rx + 24 * mm, yy + 0.5, f"FROM {sc[k]['answered']} ANSWERS")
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
    d.y -= 3 * 17 * mm + 3 * mm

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
    d.y = d.text(a.get('coreWantWhy', ''), MAR, d.y, TW * 0.9, 'GeistMed', 10, TEXT, 15) - 2 * mm
    d.y = d.text("If this doesn't fit, cross it out and write the one that does.", MAR, d.y, TW, 'Geist', 7.5, TEXT_3, 11) - 5 * mm
    evs = (a.get('evidence') or [])[:3]
    d.need(5 * mm + sum(d.h('“' + e.get('quote', '') + '”', 'Geist', 8.5, TW - 28 * mm, 12.5) + 3 * mm for e in evs))
    d.label('The evidence, in your words', MAR, d.y); d.y -= 5 * mm
    for ev in evs:
        t = '“' + ev.get('quote', '') + '”'
        d.label(QLABEL.get(ev.get('q', ''), ''), MAR, d.y)
        d.y = d.text(t, MAR + 28 * mm, d.y, TW - 28 * mm, 'Geist', 8.5, TEXT, 12.5) - 3 * mm

    # ===================== 03 Loop =====================
    d.y -= 4 * mm
    d.section('03', 'The loop it creates', 88 * mm,
              'What keeps the pattern running day to day, built from your answers.')
    lcy = d.y - 38 * mm
    loop_diagram(c, W / 2, lcy, 58 * mm, 30 * mm, a.get('loop') or {}, want.capitalize() if want else '')
    d.y = lcy - 30 * mm - 14 * mm
    d.y = d.text(a.get('loopNote', ''), MAR, d.y, TW * 0.9, 'Geist', 9, TEXT_2, 14) - 6 * mm

    prot = a.get('protection', '')
    belief = (a.get('belief') or '').strip().strip('"“”')
    colw3 = (TW - 8 * mm) / 2
    ph = d.h(prot, 'Geist', 9, colw3, 13.5) + 8 * mm
    bh2 = d.h('“' + belief + '”', 'GeistMed', 10.5, colw3 - 10 * mm, 14.5) + 22 * mm if belief else 0
    d.need(max(ph, bh2) + 4 * mm)
    top = d.y
    d.label('What it protects you from', MAR, top)
    d.text(prot, MAR, top - 6 * mm, colw3, 'Geist', 9, TEXT, 13.5)
    if belief:
        bx = MAR + colw3 + 8 * mm
        c.setFillColor(STONE); c.rect(bx, top - bh2 + 3 * mm, colw3, bh2, fill=1, stroke=0)
        d.label('A belief that would make this make sense', bx + 5 * mm, top - 3 * mm, TEXT_2, 5.5)
        yy = d.text('“' + belief + '”', bx + 5 * mm, top - 10 * mm, colw3 - 10 * mm, 'GeistMed', 10.5, TEXT, 14.5) - 1.5 * mm
        d.text('Check whether it is true. And whether it has always been true.', bx + 5 * mm, yy, colw3 - 10 * mm, 'Geist', 7.5, TEXT_2, 11)
    d.y = top - max(ph, bh2) - 6 * mm
    d.need(12 * mm)
    d.y = d.text(('Seeing the loop is the first half. The last section points to a few things worth exploring next.')
                 if a.get('journey') == 'discovery' else
                 ('Seeing the loop is the first half. The second half is a different morning, repeated. '
                  'The last section shows the practice I built for that.'), MAR, d.y, TW * 0.9, 'Geist', 8, TEXT_3, 12) - 6 * mm
    if needs_care(answers):
        d.need(d.h(CARE, 'Geist', 8, TW, 12) + 8 * mm)
        d.rule(MAR, d.y + 2 * mm, TW); d.y -= 3 * mm
        d.y = d.text(CARE, MAR, d.y, TW, 'Geist', 8, TEXT_2, 12) - 6 * mm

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
        c.setFont('Mono', 5); c.setFillColor(TEXT); c.drawCentredString(mx, top - box / 2 - 1.8, 'AND')
        d.y = top - box - 5 * mm
        d.y = d.text(ct.get('meaning', ''), MAR, d.y, TW, 'GeistMed', 9, TEXT, 13) - 7 * mm
    cost = a.get('cost', '')
    if cost:
        hh = d.h(cost, 'Geist', 11, TW, 16) + 12 * mm
        d.need(hh)
        c.setStrokeColor(TEXT); c.setLineWidth(1.6); c.line(MAR, d.y, MAR + TW, d.y)
        d.label('What it costs you', MAR, d.y - 5 * mm)
        d.y = d.text(cost, MAR, d.y - 11 * mm, TW, 'Geist', 11, TEXT, 16) - 8 * mm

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
    exps = list((a.get('experiments') or [])[:2])
    q19 = (answers.get('q19') or '').strip() or (answers.get('q11') or '').strip()
    exps.append({'title': 'Write one morning from the future',
                 'detail': ('Tomorrow, before your phone, write one ordinary day from the life you described '
                            f'(“{short_quote(q19, 10)}”) as if you already lived it. Then write one thing that person would do today. Do it.')
                           if q19 else 'Tomorrow, before your phone, write one ordinary day from the life you want as if you '
                           'already lived it. Then write one thing that person would do today. Do it.'})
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
    if a.get('journey') == 'discovery':
        explore_section(d, c, a)
    else:
        protocol_section(d, c, a)

    # ===================== How it works + notice =====================
    how_and_notice(d, c)
    d.save()


def explore_section(d, c, a):
    """Discovery journey: up to three free resources chosen for this person, or a question to take away."""
    items = (a.get('explore') or [])[:3]
    fb = (a.get('fallback') or '').strip()
    inner = TW - 16 * mm
    rows = []
    for ex in items:
        fmt = FORMAT_LABEL.get(ex.get('format'), (ex.get('format') or '').capitalize())
        if ex.get('minutes'):
            fmt += f" · {ex['minutes']} min"
        rows.append((fmt, ex.get('title', ''), ex.get('why', ''), ex.get('url', '')))
    rows_h = sum(d.h(t, 'GeistMed', 10.5, inner, 14) + d.h(w, 'Geist', 8.5, inner, 12.5) + 17 * mm for _, t, w, _u in rows)
    fb_label = 'A question to take with you' if not items else 'One more thing to try'
    fb_h = (d.h(fb, 'GeistMed', 10, inner, 14) + 12 * mm) if fb and len(items) < 3 else 0
    close = ({1: "It's free. ", 2: 'Both are free. ', 3: 'All of these are free. '}.get(len(items), '') + EXPLORE_CLOSE)
    bh = rows_h + fb_h + d.h(close, 'Geist', 8.5, inner, 12.5) + 24 * mm
    d.section('07', 'A few things worth exploring', bh)
    top = d.y + 2 * mm
    c.setFillColor(INK); c.rect(MAR, top - bh, TW, bh, fill=1, stroke=0)
    x0 = MAR + 8 * mm
    d.label('Chosen from your answers', x0, top - 8 * mm, HexColor('#8C8A85'))
    yy = top - 14 * mm
    for fmt, title, why, url in rows:
        d.rule(x0, yy + 1 * mm, inner, RULE_INK); yy -= 4 * mm
        d.label(fmt, x0, yy, HexColor('#8C8A85'), 5.8)
        yy -= 5 * mm
        y_title = yy
        yy = d.text(title + '  \u2197', x0, yy, inner, 'GeistMed', 10.5, ON_INK, 14)
        if url:
            c.linkURL(url, (x0, yy + 2 * mm, x0 + inner, y_title + 4 * mm), relative=0)
        yy = d.text(why, x0, yy - 1 * mm, inner, 'Geist', 8.5, ON_INK_2, 12.5) - 5 * mm
    if fb_h:
        d.rule(x0, yy + 1 * mm, inner, RULE_INK); yy -= 4 * mm
        d.label(fb_label, x0, yy, HexColor('#8C8A85'), 5.8); yy -= 5 * mm
        yy = d.text(fb, x0, yy, inner, 'GeistMed', 10, ON_INK, 14) - 5 * mm
    d.rule(x0, yy + 1 * mm, inner, RULE_INK); yy -= 4 * mm
    yy = d.text(close, x0, yy, inner, 'Geist', 8.5, ON_INK_2, 12.5)
    c.setFont('GeistMed', 8.5); c.setFillColor(ON_INK); c.drawString(x0, yy - 2 * mm, 'Benoit')
    d.y = top - bh - 10 * mm


def protocol_section(d, c, a):
    """Practice journey (from the 15-minute video): unchanged."""
    bridge = a.get('bridge', '')
    rows = [('Morning · 15 minutes', 'Write one specific day from your future as if you already lived it. Then what that person would do today. A few minutes of mental rehearsal.'),
            ('During the day', 'A running record of evidence that the future you wrote is starting to show up.'),
            ('Evening', 'A short review.')]
    inner = TW - 16 * mm
    lw = 34 * mm
    rows_h = sum(max(d.h(t, 'Geist', 8.5, inner - lw, 12.5), 12.5) + 5 * mm for _, t in rows)
    bh = (d.h(bridge, 'GeistMed', 11.5, inner, 16) + d.h(MECH, 'Geist', 9, inner, 13.5) + rows_h
          + d.h(CLOSE, 'Geist', 8.5, inner - 66 * mm, 12.5) + 58 * mm)
    d.section('07', 'Where this leads', bh)
    top = d.y + 2 * mm
    c.setFillColor(INK); c.rect(MAR, top - bh, TW, bh, fill=1, stroke=0)
    x0 = MAR + 8 * mm
    d.label('The Double-Entry Protocol', x0, top - 8 * mm, HexColor('#8C8A85'))
    yy = d.text(bridge, x0, top - 15 * mm, inner, 'GeistMed', 11.5, ON_INK, 16) - 3 * mm
    yy = d.text(MECH, x0, yy, inner, 'Geist', 9, ON_INK_2, 13.5) - 3 * mm
    for lbl, t in rows:
        d.rule(x0, yy + 1 * mm, inner, RULE_INK); yy -= 3.5 * mm
        d.label(lbl, x0, yy, HexColor('#8C8A85'), 5.8)
        yy = min(d.text(t, x0 + lw, yy, inner - lw, 'Geist', 8.5, ON_INK, 12.5), yy - 12.5) - 1.5 * mm
    d.rule(x0, yy + 1 * mm, inner, RULE_INK); yy -= 4 * mm
    d.text('One journal, written from both ends. Six modules. Self-directed. No calls.', x0, yy, inner, 'Geist', 8.5, ON_INK_2, 12.5)
    d.label('$247 · One time · 60 days', x0 + inner, yy, ON_INK_2, 6.5, right=True)
    yy -= 9 * mm
    bw, bhh = 60 * mm, 10 * mm; bx, by = x0, yy - bhh + 4 * mm
    c.setFillColor(ON_INK); c.rect(bx, by, bw, bhh, fill=1, stroke=0)
    c.setFont('Mono', 7.5); c.setFillColor(INK); c.drawCentredString(bx + bw / 2, by + bhh / 2 - 2.5, 'SEE THE PROTOCOL  \u2197')
    c.linkURL(PROTOCOL_URL, (bx, by, bx + bw, by + bhh), relative=0)
    cy2 = d.text(CLOSE, bx + bw + 6 * mm, by + bhh - 2.5 * mm, inner - bw - 6 * mm, 'Geist', 8.5, ON_INK_2, 12.5)
    c.setFont('GeistMed', 8.5); c.setFillColor(ON_INK); c.drawString(bx + bw + 6 * mm, cy2 - 1 * mm, 'Benoit')
    d.y = top - bh - 10 * mm


def how_and_notice(d, c):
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


if __name__ == '__main__':
    ans, an = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
    generate(ans, an, sys.argv[3]); print('PDF saved: ' + sys.argv[3])
