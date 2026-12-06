"""Misalignment map: a fixed, transparent formula on the multiple-choice answers.

Each answer carries a weight from 0 (aligned) to 3 (misaligned). Each of the
questionnaire's four sections becomes a percentage. Same answers, same map.
"""
import re

def _n(s):
    s = (s or '').lower().replace('’', "'")
    return re.sub(r'[^a-z0-9 ]+', ' ', s).split()

def _pick(answer, options):
    """Return the weight of the option the answer matches (first 3 words), else None."""
    a = ' '.join(_n(answer))
    for opt, w in options:
        o = ' '.join(_n(opt))
        if a and (a == o or a.startswith(o + ' ')):
            return w
    return None

AXES = {
    'surface': ('Surface', 'Does your daily life fit what you value?', [
        ('q1', [('Never', 0), ('Sometimes', 1), ('Often', 2), ('Almost every day', 3)]),
        ('q2', [('Calm satisfaction', 0), ('Guilt that you', 2), ('Restlessness', 2), ('Emptiness you', 3)]),
        ('q3', [('All of it', 0), ('About half', 1), ('Maybe less than', 2), ('None I would', 3)]),
        ('q4', [('Curiosity and creation', 0), ('Fear of losing', 2), ('Obligation to keep', 3), ('Habit It', 2)]),
        ('q5', [('Focused and free', 0), ('Efficient but tense', 1), ('Productive but drained', 2), ('Running on autopilot', 3)]),
    ]),
    'internal': ('Internal', 'Are you connected to what you actually want?', [
        ('q6', [('Pride that lasts', 0), ('Relief that it', 1), ('Immediate pressure to', 2), ('Nothing Just the', 3)]),
        ('q8', [('know what I', 1.5), ('I don t', 3)]),
        ('q9', [('Fear of instability', 2), ('Guilt of letting', 2), ('Not knowing what', 2), ('Comfort It s', 3)]),
    ]),
    'next': ('Next version', 'How close are you to acting on it?', [
        ('q12', [('Freedom', 0), ('Excitement', 0), ('Fear', 2), ('Guilt', 3)]),
        ('q15', [('Already in motion', 0), ('Ready to act', 1), ('Gathering courage', 2), ('Just thinking about', 3)]),
    ]),
    'deathbed': ('Deathbed', 'Would you regret this path?', [
        ('q16', [('I used everything', 0), ('I did great', 1.5), ('I played safe', 3), ('I can see', 3)]),
        ('q17', [('I m building something I ll', 0), ('I m building something that', 3), ('I m still proving', 2.5), ('I don t even', 3)]),
    ]),
}
ORDER = ['surface', 'internal', 'next', 'deathbed']

def score(answers):
    out = {}
    for key in ORDER:
        label, question, items = AXES[key]
        got = [(_pick(answers.get(q, ''), opts), 3) for q, opts in items]
        got = [(w, m) for w, m in got if w is not None]
        pct = round(100 * sum(w for w, _ in got) / sum(m for _, m in got)) if got else None
        out[key] = {'label': label, 'question': question, 'misalignment': pct, 'answered': len(got), 'of': len(items)}
    vals = [v['misalignment'] for v in out.values() if v['misalignment'] is not None]
    overall = round(sum(vals) / len(vals)) if vals else None
    out['overall'] = overall
    out['range'] = (max(0, overall - 4), min(100, overall + 4)) if overall is not None else None
    return out
