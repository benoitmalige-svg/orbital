#!/usr/bin/env python3
"""Build the public record index: one row per passage of Benoît's own words.

    python3 record/build_record.py

Reads
  library/library.json                  letters
  record/sources/books/*.txt            book texts (one file per book, NOT committed)
  record/sources/books.json             book metadata (title, date, url)
Writes
  home/record/index.json                letters, served at www.benoitmalige.com/record/index.json
  api/_record/books.enc                 book passages, encrypted, read only by /api/record-books

Rules this script follows (see record/README.md):
  * Quotes are his exact words. The only changes are markdown syntax removed
    (**bold**, "## ", link URLs) and line wraps from the book PDF joined.
  * Promotional letters (tagged only "Announcements & offers") are left out,
    and hidden letters stay out until their date.
"""
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "home" / "record" / "index.json"
SEALED = ROOT / "api" / "_record" / "books.enc"
TODAY = datetime.date.today().isoformat()

MIN_WORDS = 45      # a passage grows until it has at least this many words
MAX_WORDS = 150     # and stops before going past this
SPLIT_WORDS = 190   # a single paragraph longer than this is split at sentences

SIGN_OFFS = {"until next time,", "benoit", "benoît", "talk soon,", "- benoit", "— benoit",
             "see you next week,", "with love,", "cheers,", "until next week,", "ben.", "ben"}

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def words(s):
    return len(s.split())


def human_date(iso):
    y, m, d = iso.split("-")
    return f"{MONTHS[int(m) - 1]} {int(d)}, {y}"


SENT_END = re.compile(r'(?<=[.!?…])["”’)]*\s+(?=[“"‘(A-Z0-9])')


def split_long(par):
    """Split one long paragraph at sentence ends into ~100-word pieces."""
    if words(par) <= SPLIT_WORDS:
        return [par]
    sents = SENT_END.split(par)
    out, cur = [], []
    for s in sents:
        cur.append(s)
        if words(" ".join(cur)) >= 100:
            out.append(" ".join(cur))
            cur = []
    if cur:
        if out and words(" ".join(cur)) < 30:
            out[-1] = out[-1] + " " + " ".join(cur)
        else:
            out.append(" ".join(cur))
    # The split used the original whitespace (single spaces); re-check
    # that nothing was lost.
    assert re.sub(r"\s+", " ", " ".join(out)) == re.sub(r"\s+", " ", par)
    return out


def keep(pars):
    """Leave out fragments that don't stand on their own: a passage under
    8 words, or a short lead-in to a list or image ("...try this:")."""
    text = " ".join(pars)
    if words(text) < 8:
        return False
    if words(text) < 15 and text.rstrip().endswith(":"):
        return False
    return True


def chunk(blocks):
    """blocks: list of (section, paragraph). Returns list of (section, [paragraphs]).

    Paragraphs are grouped in order, never across a section heading, into
    passages of roughly MIN_WORDS..MAX_WORDS words.
    """
    passages = []
    cur, cur_sec = [], None

    def flush():
        nonlocal cur
        if cur:
            passages.append((cur_sec, cur))
        cur = []

    for sec, par in blocks:
        if sec != cur_sec:
            flush()
            cur_sec = sec
        for piece in split_long(par):
            n = words(" ".join(cur))
            if cur and (n >= MIN_WORDS or n + words(piece) > MAX_WORDS):
                flush()
            cur.append(piece)
    flush()

    # Fold a tiny passage into the one before it when they share a section.
    merged = []
    for sec, pars in passages:
        if merged and merged[-1][0] == sec and words(" ".join(pars)) < 20 \
                and words(" ".join(merged[-1][1] + pars)) <= MAX_WORDS + 40:
            merged[-1] = (sec, merged[-1][1] + pars)
        else:
            merged.append((sec, pars))
    return [(sec, pars) for sec, pars in merged if keep(pars)]


# --------------------------------------------------------------------------- letters

def clean_md(line):
    line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)          # images
    line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)      # links -> text
    line = line.replace("**", "")
    line = re.sub(r"^#{1,6}\s+", "", line)
    return line.strip()


def is_heading_line(raw, clean):
    if raw.lstrip().startswith("#"):
        return True
    if not clean or words(clean) > 9:
        return False
    if re.search(r"[.!?:;,”\"’…)]$", clean):
        return False
    if re.match(r"^(\d+\.|[-*•])\s", clean):
        return False
    return True


def letters():
    lib = json.loads((ROOT / "library" / "library.json").read_text(encoding="utf-8"))
    rows, skipped = [], []
    for e in lib:
        topics = e.get("topics") or []
        if topics and all(t == "Announcements & offers" for t in topics):
            skipped.append((e["slug"], "promotional"))
            continue
        if e.get("hidden") and e["date"] > TODAY:
            skipped.append((e["slug"], "hidden until " + e["date"]))
            continue
        topics = [t for t in topics if t != "Announcements & offers"]
        blocks, sec = [], None
        for raw in e["text"].split("\n"):
            c = clean_md(raw)
            if not c:
                continue
            if c.lower() in SIGN_OFFS or c.lower().startswith("until next time"):
                continue
            if is_heading_line(raw, c):
                sec = c
                continue
            blocks.append((sec, c))
        url = f"https://www.benoitmalige.com/letters/{e['slug']}"
        for i, (sec, pars) in enumerate(chunk(blocks), 1):
            rows.append({
                "id": f"letter-{e['slug']}-{i:02d}",
                "quote": "\n".join(pars),
                "date": e["date"],
                "year": int(e["date"][:4]),
                "source_type": "Letter",
                "source_title": e["title"],
                "url": url,
                "locator": f"Letter, {human_date(e['date'])}" + (f" · {sec}" if sec else ""),
                "topics": topics,
                "series_or_context": sec or "",
            })
    return rows, skipped


# --------------------------------------------------------------------------- books

def norm(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower().replace("’", "'"))


def book_identity_tax(text):
    """The Identity Tax: one paragraph per line, blank lines between.

    Structure: Introduction, Act I-III (roman numeral line + 'Act ...' line),
    chapters (number line + title line), Epilogue. A few chapters carry a
    sub-heading (a short line with no closing punctuation).
    """
    lines = [l.strip() for l in text.split("\n")]
    start = [i for i, l in enumerate(lines) if l == "Introduction"][1]  # skip the contents page
    end = lines.index("The Investigation Continues", start)            # back-matter offer, left out
    lines = [l for l in lines[start:end] if l]
    blocks = []
    chapter, act, section = "Introduction", None, None
    i = 0
    while i < len(lines):
        l = lines[i]
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if l in ("Introduction", "Epilogue"):
            chapter, section = l, None
        elif re.fullmatch(r"I{1,3}", l) and nxt.startswith("Act "):
            act = nxt
            i += 1
        elif re.fullmatch(r"\d{1,2}", l):
            chapter, section = f"Chapter {l}: {nxt}", None
            i += 1
        elif not re.search(r"[.!?:;,”\"’…)*]$", l) and words(l) <= 9:
            section = l
        else:
            blocks.append(((act, chapter, section), l))
        i += 1
    return blocks


UFYT_PARTS = ["Part I: Wake the F*ck Up", "Part II: The Rewiring Process",
              "Part III: The Identity Shift", "PART IV: What’s Next?"]
UFYT_CHAPTERS = [
    "Chapter 1: The Hidden Cost of Comfort",
    "Chapter 2: The Illusion of Being Stuck",
    "Chapter 3: You’re Not Broken—Your Brain’s Just Addicted to Thinking",
    "Chapter 4: Give It a Job",
    "Chapter 5: How to Think Less and Learn Faster.",
    "Chapter 6: Write to Think",
    "Chapter 7: Stop Chasing Passion. Engineer Purpose Instead.",
    "Chapter 8: Solving Problems Like a Mental Engineer",
    "Chapter 9: From Productivity Porn to Real Progress",
    "Chapter 10: The Universe Has a Crush on You. Let it.",
    "Chapter 11: Stop Trying to Be Happy. Do This Instead.",
    "Chapter 12: The F*ck It Philosophy",
    "Chapter 13: The real Work Starts Here.",
]


def book_ufyt(text):
    """Unf*ck Your Thinking: exported from a PDF, so lines are hard-wrapped
    (~55 characters) and pages are separated by <<PB>>.

    A paragraph ends on a line that closes with punctuation and is shorter
    than the column. Chapter and part titles are matched against the
    contents page; sub-headings are short Title Case lines with no closing
    punctuation.
    """
    raw = text.split("\n")
    start = [i for i, l in enumerate(raw) if l.strip() == "Introduction:"][0]
    lines = [l.strip() for l in raw[start:] if l.strip() and l.strip() != "<<PB>>"]

    def title_case(s):
        w = s.split()
        return sum(1 for x in w if x[0].isupper() or not x[0].isalpha()) / len(w) >= 0.6

    def heading(i):
        s = lines[i]
        if words(s) > 9 or not re.search(r"[A-Za-z]", s) or s.startswith("•"):
            return False
        if "=" in s or re.search(r"[.!?:;,”\"’…)\-—]$", s) or re.search(r"\.\s", s):
            return False
        prev = lines[i - 1] if i else ""
        if prev.endswith("—"):
            return False
        return title_case(s) and (not prev or re.search(r"[.!?:;”\"’…)]$", prev))

    part, chapter, section = None, "Introduction", None
    blocks, cur = [], []

    def end_par():
        nonlocal cur
        if cur:
            par = ""
            for piece in cur:
                par = piece if not par else (par + piece if par.endswith("—") else par + " " + piece)
            blocks.append(((part, chapter, section), par))
        cur = []

    i = 0
    while i < len(lines):
        s = lines[i]
        # Part / chapter titles: consume as many lines as the title spans.
        matched = None
        for t in UFYT_PARTS + UFYT_CHAPTERS:
            if norm(s) and norm(t).startswith(norm(s)) and (s.startswith("Part") or s.startswith("PART") or s.startswith("Chapter")):
                acc, j = "", i
                while j < len(lines) and len(norm(acc)) < len(norm(t)):
                    acc += lines[j]
                    j += 1
                if norm(acc) == norm(t):
                    matched = (t, j)
                break
        if matched:
            end_par()
            t, i = matched
            if t.lower().startswith("part"):
                part, chapter, section = t, None, None
            else:
                chapter, section = t, None
            continue
        if s == "Introduction:":
            i += 1
            continue
        if heading(i):
            end_par()
            h, j = s, i + 1
            # a heading wrapped onto a second short line
            while j < len(lines) and words(lines[j]) <= 4 and title_case(lines[j]) \
                    and not lines[j].endswith(".") and words(h) >= 5:
                h += " " + lines[j]
                j += 1
            section = h
            i = j
            continue
        if s.startswith("•"):
            end_par()
        cur.append(s)
        if re.search(r"[.!?:”\"’…)]$", s) and len(s) < 44:
            end_par()
        i += 1
    end_par()
    return blocks


# --------------------------------------------------------------------------- YouTube

# Non-speech tags the auto-captions insert ("[music]", "[clears throat]"). They
# are not his words, so they are removed; nothing else in the text changes.
YT_TAG = re.compile(r"\s*\[[a-z ]+\]\s*")
# A passage that talks about an offer (books, Les Essais, links, comments) is
# promotional and left out, like promotional letters.
YT_PROMO = re.compile(
    r"link (?:is )?(?:below|in the description)|in (?:my|the) bio|newsletter|les essais|lizit|lizip|lizet|"
    r"double entry protocol|proximity to thought|comment [\"“]?\w+[\"”]? (?:on|below)|\bsubscribe\b|"
    r"me\.benoitmalige|monthly printed|printed publication|send (?:it|you) (?:to )?(?:you|the)|"
    r"just comment|in the comments|i'll send (?:it|you|them)|link on my profile|"
    r"through the book with me|purpose of this book|partially releasing",
    re.I)


def ts_seconds(ts):
    sec = 0
    for part in ts.split(":"):
        sec = sec * 60 + int(part)
    return sec


def ts_label(sec):
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def youtube():
    src_dir = ROOT / "record" / "sources" / "youtube"
    rows, dropped = [], []
    seen = set()   # 6-word shingles of every earlier video, to catch reposts
    videos = [json.loads(f.read_text(encoding="utf-8")) for f in src_dir.glob("*.json")]
    for v in sorted(videos, key=lambda v: v["publish"]):
        # One stream of words, each word tagged with its caption's start time.
        words_t = []
        for ts, text in v["segs"]:
            text = YT_TAG.sub(" ", text).strip()
            for w in text.split():
                words_t.append((w, ts_seconds(ts)))
        # Sentences: a word ending in . ! or ? closes one.
        sentences, cur = [], []
        for w, t in words_t:
            cur.append((w, t))
            if re.search(r"[.!?][\"”’)]*$", w):
                sentences.append(cur)
                cur = []
        if cur:
            sentences.append(cur)
        # Very long run-on "sentences" from the captions are cut every 120 words.
        pieces = []
        for snt in sentences:
            for i in range(0, len(snt), 120):
                pieces.append(snt[i:i + 120])
        # Group sentences into passages of roughly MIN_WORDS..MAX_WORDS words.
        passages, cur = [], []
        for snt in pieces:
            if cur and (len(cur) >= MIN_WORDS or len(cur) + len(snt) > MAX_WORDS):
                passages.append(cur)
                cur = []
            cur = cur + snt
        if cur:
            if passages and len(cur) < 20:
                passages[-1] = passages[-1] + cur
            else:
                passages.append(cur)
        date = v["publish"][:10]
        n = 0
        this_video = set()
        for p in passages:
            quote = " ".join(w for w, _ in p)
            if len(p) < 8:
                continue
            low = [w.lower().strip(".,!?\"“”’'") for w, _ in p]
            sh = {tuple(low[i:i + 6]) for i in range(len(low) - 5)}
            this_video |= sh
            if sh and len(sh & seen) / len(sh) >= 0.8:
                dropped.append((v["id"], ts_label(p[0][1]), "REPOST: " + quote[:80]))
                continue
            if YT_PROMO.search(quote):
                dropped.append((v["id"], ts_label(p[0][1]), quote[:90]))
                continue
            n += 1
            start = p[0][1]
            rows.append({
                "id": f"youtube-{v['id']}-{n:03d}",
                "quote": quote,
                "date": date,
                "year": int(date[:4]),
                "source_type": "YouTube video",
                "source_title": v["title"],
                "url": f"https://www.youtube.com/watch?v={v['id']}&t={start}s",
                "locator": f"YouTube, {ts_label(start)}",
                "topics": [],
                "series_or_context": v["title"],
                "transcript": "auto" if v.get("kind", "").startswith("asr") else "manual",
            })
        seen |= this_video
    return rows, dropped


# --------------------------------------------------------------------------- instagram

# A sentence or line that asks for a comment, a DM or a click, or pitches a
# product, is promotional. It is left out, and no passage runs across the gap.
IG_PROMO = re.compile(
    r"\bcomment\s+(?:the word\s+)?[\"“'‘]?[A-Z][A-Z0-9 ]{1,}\b|\bcomment [\"“'‘]\w+|comment (?:below|it|me)\b|"
    r"link (?:is )?in (?:my |the )?(?:bio|profile)|link in my profile|\bin (?:my |the )?bio\b|book link|"
    r"\bDM me\b(?! to say)|I['’]ll (?:send|point|show|shoot|give|dm|reach out)|send (?:it|you) (?:to you|the)|"
    r"les essais|double[- ]entry protocol|second life protocol|misalignment (?:quiz|diagnostic)|"
    r"free diagnostic|identity diagnosis|instant access|pre-?order|link is now automated|"
    r"real book\b|get (?:the|my) book|newsletter|\bsubscribe\b|me\.benoitmalige|"
    r"linked in my profile|link to my profile|in the comments|protocol (?:built|designed)|"
    r"(?:a|this|the) manuscript that|manuscript (?:that is|has been) circulating|edition ships|provide (?:you )?access",
    re.I)
HASHTAGS = re.compile(r"(?:\s*#[\w’'-]+)+\s*$")
SLIDE = re.compile(r"^Slide (\d+):\s*", re.M)


def ig_units_text(text, join):
    """Split a caption or on-screen text into lines; a promo line becomes a gap (None)."""
    units = []
    for line in text.split("\n"):
        line = line.strip()
        if line.lower().rstrip(":") == "hashtags":
            continue
        line = HASHTAGS.sub("", line).strip()
        if not line:
            continue
        if IG_PROMO.search(line):
            # keep the sentences of the line that are not the pitch
            for sent in SENT_END.split(line):
                units.append(None if IG_PROMO.search(sent) else sent)
        else:
            units.append(line)
    return units


def ig_units_speech(text):
    """Auto-caption text: sentences, run-ons cut every 120 words."""
    units = []
    for sent in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        if IG_PROMO.search(sent) or YT_PROMO.search(sent):
            units.append(None)
            continue
        w = sent.split()
        for i in range(0, len(w), 120):
            units.append(" ".join(w[i:i + 120]))
    return units


def ig_group(units, join):
    """units: list of (text or None, tag). Group into passages of MIN..MAX words,
    never across a gap (None). Returns list of (text, [tags])."""
    runs, run = [], []
    for u in units + [(None, None)]:
        if u[0] is None:
            if run:
                runs.append(run)
            run = []
        else:
            run.append(u)
    out = []
    for run in runs:
        groups, cur = [], []
        for text, tag in run:
            n = words(" ".join(t for t, _ in cur))
            # a piece that starts in lowercase continues the sentence before it
            cont = text[:1].islower() and n + words(text) <= MAX_WORDS + 40
            if cur and not cont and (n >= MIN_WORDS or n + words(text) > MAX_WORDS):
                groups.append(cur)
                cur = []
            cur.append((text, tag))
        if cur:
            last = " ".join(t for t, _ in cur)
            prev = " ".join(t for t, _ in groups[-1]) if groups else ""
            if groups and words(last) < 20 and words(prev + " " + last) <= MAX_WORDS + 40:
                groups[-1] += cur
            else:
                groups.append(cur)
        for g in groups:
            text = join.join(t for t, _ in g)
            tags = []
            for _, tag in g:
                if tag not in tags:
                    tags.append(tag)
            if words(text) >= 8:
                out.append((text, tags))
    return out


def shingles(text):
    text = text.translate(str.maketrans("’‘“”—–", "''\"\"  "))
    low = [w.lower().strip(".,!?\"'*:;…()") for w in text.split()]
    return {tuple(low[i:i + 6]) for i in range(len(low) - 5)}


def instagram(earlier_rows):
    src = ROOT / "record" / "sources" / "instagram" / "posts.json"
    if not src.exists():
        return [], []
    posts = json.loads(src.read_text(encoding="utf-8"))
    # Earliest date each 6-word run appears in letters and YouTube, to drop reposts.
    first_seen = {}
    for r in earlier_rows:
        for sh in shingles(r["quote"]):
            if sh not in first_seen or r["date"] < first_seen[sh]:
                first_seen[sh] = r["date"]
    rows, dropped = [], []
    for p in sorted(posts, key=lambda p: (p["date"], p["path"])):
        code = p["path"].split("/")[-1]
        kind = "carousel" if p.get("slides") else ("reel" if p["path"].startswith("reel/") else "post")
        date = p["date"]
        title_src = p.get("caption") or p.get("onscreen") or ""
        if not title_src and p.get("slides"):
            title_src = SLIDE.sub("", p["slides"])
        title = next((HASHTAGS.sub("", l).strip() for l in title_src.split("\n")
                      if HASHTAGS.sub("", l).strip()), "") or f"Instagram {kind}"
        if len(title) > 90:
            title = title[:88].rsplit(" ", 1)[0] + "…"
        parts = []   # (passage text, locator, auto)
        if p.get("caption"):
            for t, _ in ig_group([(u, None) for u in ig_units_text(p["caption"], "\n")], "\n"):
                parts.append((t, "Instagram caption", False))
        if p.get("slides"):
            units = []
            chunks = SLIDE.split(p["slides"])
            for i in range(1, len(chunks), 2):
                n = int(chunks[i])
                # all-caps lines with no sentence end are diagram labels
                lines = [l for l in chunks[i + 1].split("\n")
                         if not (l.upper() == l and re.search(r"[A-Z]{2}", l) and not re.search(r"[.!?]\s*$", l))]
                # the slide text is wrapped to the slide's width; the wraps are joined
                body = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "-", "\n".join(lines))
                paras = [" ".join(par.split()) for par in re.split(r"\n\s*\n", body)]
                for u in ig_units_text("\n".join(x for x in paras if x), "\n"):
                    units.append((u, n))
            for t, tags in ig_group(units, "\n"):
                tags = [x for x in tags if x is not None]
                loc = f"slide {tags[0]}" if len(tags) == 1 else f"slides {tags[0]}–{tags[-1]}"
                parts.append((t, f"Instagram carousel, {loc}", False))
        if p.get("onscreen"):
            if p.get("onscreen_is_captions"):
                units = ig_units_speech(p["onscreen"].replace("\n", " "))
                for t, _ in ig_group([(u, None) for u in units], " "):
                    parts.append((t, "Instagram reel, auto captions", True))
            else:
                for t, _ in ig_group([(u, None) for u in ig_units_text(p["onscreen"], "\n")], "\n"):
                    parts.append((t, "Instagram reel, text on screen", False))
        if p.get("transcript"):
            for t, _ in ig_group([(u, None) for u in ig_units_speech(p["transcript"])], " "):
                parts.append((t, "Instagram reel, auto captions", True))
        if p.get("transcribed"):
            # speech-to-text from a free transcription site, not Instagram's own captions
            for t, _ in ig_group([(u, None) for u in ig_units_speech(p["transcribed"])], " "):
                parts.append((t, "Instagram reel, transcribed", True))
        n = 0
        for text, loc, auto in parts:
            sh = shingles(text)
            if sh and sum(1 for x in sh if first_seen.get(x, "9999") <= date) / len(sh) >= 0.8:
                dropped.append((code, "REPOST: " + text[:80].replace("\n", " ")))
                continue
            for x in sh:
                if date < first_seen.get(x, "9999"):
                    first_seen[x] = date
            n += 1
            row = {
                "id": f"instagram-{code}-{n:03d}",
                "quote": text,
                "date": date,
                "year": int(date[:4]),
                "source_type": f"Instagram {kind}",
                "source_title": title,
                "url": f"https://www.instagram.com/{p['path']}/",
                "locator": loc,
                "topics": [],
                "series_or_context": p.get("context") or f"Instagram {kind}",
            }
            if auto:
                row["transcript"] = "auto"
            rows.append(row)
    return rows, dropped


# --------------------------------------------------------------------------- youtube shorts

# shorts.txt holds only the parts of each Short not already in the record
# (letters, long videos, Instagram). "@@ id | Mon D, YYYY | title" starts a
# Short; "T " lines are auto captions, "D " lines the description.
PLAIN_TITLE = re.compile(r"^(?:[A-Z][a-z]+ \d{1,2}, \d{4}|[\W_]*)$")


def shorts(earlier_rows):
    src = ROOT / "record" / "sources" / "youtube" / "shorts.txt"
    if not src.exists():
        return [], []
    items, cur = [], None
    for line in src.read_text(encoding="utf-8").split("\n"):
        if line.startswith("@@ "):
            sid, d, title = [x.strip() for x in line[3:].split("|", 2)]
            mon, day, yr = d.replace(",", "").split()
            cur = {"id": sid, "date": f"{yr}-{MONTHS.index(mon) + 1:02d}-{int(day):02d}",
                   "title": title, "parts": []}
            items.append(cur)
        elif line[:2] in ("T ", "D "):
            cur["parts"].append([line[0], line[2:].strip()])
        elif line.strip() and cur and cur["parts"]:
            cur["parts"][-1][1] += "\n" + line.strip()
    first_seen = {}
    for r in earlier_rows:
        for sh in shingles(r["quote"]):
            if r["date"] < first_seen.get(sh, "9999"):
                first_seen[sh] = r["date"]
    rows, dropped = [], []
    for s in sorted(items, key=lambda s: (s["date"], s["id"])):
        title = HASHTAGS.sub("", s["title"]).strip()
        if PLAIN_TITLE.match(title):
            title = "YouTube Short"
        n = 0
        for kind, text in s["parts"]:
            if words(text) < 8:
                continue
            if IG_PROMO.search(text) or YT_PROMO.search(text):
                dropped.append((s["id"], "PROMO: " + text[:80]))
                continue
            sh = shingles(text)
            if sh and sum(1 for x in sh if first_seen.get(x, "9999") <= s["date"]) / len(sh) >= 0.8:
                dropped.append((s["id"], "REPOST: " + text[:80]))
                continue
            for x in sh:
                if s["date"] < first_seen.get(x, "9999"):
                    first_seen[x] = s["date"]
            n += 1
            row = {
                "id": f"short-{s['id']}-{n:03d}",
                "quote": text,
                "date": s["date"],
                "year": int(s["date"][:4]),
                "source_type": "YouTube Short",
                "source_title": title,
                "url": f"https://www.youtube.com/shorts/{s['id']}",
                "locator": "YouTube Short, auto captions" if kind == "T" else "YouTube Short, description",
                "topics": [],
                "series_or_context": "YouTube Short",
            }
            if kind == "T":
                row["transcript"] = "auto"
            rows.append(row)
    return rows, dropped


# --------------------------------------------------------------------------- linkedin

# posts.json: one entry per LinkedIn post, {id (activity id), date, text}, the
# text as LinkedIn shows it with "...more" expanded. The date comes from the
# activity id, which encodes the time of posting.
LI_PROMO = re.compile(r"enjoy this\?|♻️|\brepost (?:it|this)\b|follow benoit malige|follow me for|"
                      r"full (?:illustrated )?essay|link below|read (?:it|the full)", re.I)


def linkedin(earlier_rows):
    src = ROOT / "record" / "sources" / "linkedin" / "posts.json"
    if not src.exists():
        return [], []
    posts = json.loads(src.read_text(encoding="utf-8"))
    first_seen = {}
    for r in earlier_rows:
        for sh in shingles(r["quote"]):
            if r["date"] < first_seen.get(sh, "9999"):
                first_seen[sh] = r["date"]
    rows, dropped = [], []
    for p in sorted(posts, key=lambda p: (p["date"], p["id"])):
        units = [None if (u is not None and LI_PROMO.search(u)) else u
                 for u in ig_units_text(p["text"], "\n")]
        title = next((u for u in units if u), "LinkedIn post")
        if len(title) > 90:
            title = title[:88].rsplit(" ", 1)[0] + "…"
        n = 0
        for text, _ in ig_group([(u, None) for u in units], "\n"):
            sh = shingles(text)
            if sh and sum(1 for x in sh if first_seen.get(x, "9999") <= p["date"]) / len(sh) >= 0.8:
                dropped.append((p["id"], "REPOST: " + text[:80].replace("\n", " ")))
                continue
            for x in sh:
                if p["date"] < first_seen.get(x, "9999"):
                    first_seen[x] = p["date"]
            n += 1
            rows.append({
                "id": f"linkedin-{p['id']}-{n:03d}",
                "quote": text,
                "date": p["date"],
                "year": int(p["date"][:4]),
                "source_type": "LinkedIn post",
                "source_title": title,
                "url": f"https://www.linkedin.com/feed/update/urn:li:activity:{p['id']}/",
                "locator": "LinkedIn post",
                "topics": [],
                "series_or_context": "LinkedIn post",
            })
    return rows, dropped


# --------------------------------------------------------------------------- x

# posts.json: his posts on X (@ABrainArchitect), read in the browser from the
# month-by-month search "from:ABrainArchitect", long posts opened in full.
# reply_to is the handle he answered (his own handle inside a thread).
X_PROMO = re.compile(r"read the introduction|for free:|watch the \d+-minute|https?://|\bt\.co/|link below|"
                     r"available (?:now|on amazon)", re.I)


def x_posts(earlier_rows):
    src = ROOT / "record" / "sources" / "x" / "posts.json"
    if not src.exists():
        return [], []
    posts = json.loads(src.read_text(encoding="utf-8"))
    first_seen = {}
    for r in earlier_rows:
        for sh in shingles(r["quote"]):
            if r["date"] < first_seen.get(sh, "9999"):
                first_seen[sh] = r["date"]
    rows, dropped = [], []
    for p in sorted(posts, key=lambda p: (p["time"], p["id"])):
        units = [None if (u is not None and (LI_PROMO.search(u) or X_PROMO.search(u))) else u
                 for u in ig_units_text(p["text"], "\n")]
        to = p.get("reply_to") or ""
        if not to:
            kind = "X post"
        elif to.lower() == "@abrainarchitect":
            kind = "X thread"
        else:
            kind = f"X reply to {to}"
        n = 0
        for text, _ in ig_group([(u, None) for u in units], "\n"):
            sh = shingles(text)
            if sh and sum(1 for x in sh if first_seen.get(x, "9999") <= p["date"]) / len(sh) >= 0.8:
                dropped.append((p["id"], "REPOST: " + text[:80].replace("\n", " ")))
                continue
            for x in sh:
                if p["date"] < first_seen.get(x, "9999"):
                    first_seen[x] = p["date"]
            n += 1
            title = text.split("\n")[0]
            if len(title) > 90:
                title = title[:88].rsplit(" ", 1)[0] + "…"
            rows.append({
                "id": f"x-{p['id']}-{n:03d}",
                "quote": text,
                "date": p["date"],
                "year": int(p["date"][:4]),
                "source_type": "X post",
                "source_title": title,
                "url": f"https://x.com/ABrainArchitect/status/{p['id']}",
                "locator": kind,
                "topics": [],
                "series_or_context": kind,
            })
    return rows, dropped


def linkedin_articles(earlier_rows):
    """articles.json: his LinkedIn articles (url, date, title, text without the header)."""
    src = ROOT / "record" / "sources" / "linkedin" / "articles.json"
    if not src.exists():
        return [], []
    arts = json.loads(src.read_text(encoding="utf-8"))
    first_seen = {}
    for r in earlier_rows:
        for sh in shingles(r["quote"]):
            if r["date"] < first_seen.get(sh, "9999"):
                first_seen[sh] = r["date"]
    rows, dropped = [], []
    for a in sorted(arts, key=lambda a: (a["date"], a["url"])):
        slug = a["url"].rstrip("/").split("/")[-1]
        units = [None if (u is not None and (LI_PROMO.search(u) or X_PROMO.search(u))) else u
                 for u in ig_units_text(a["text"], "\n")]
        n = 0
        for text, _ in ig_group([(u, None) for u in units], "\n"):
            sh = shingles(text)
            if sh and sum(1 for x in sh if first_seen.get(x, "9999") <= a["date"]) / len(sh) >= 0.8:
                dropped.append((slug, "REPOST: " + text[:80].replace("\n", " ")))
                continue
            for x in sh:
                if a["date"] < first_seen.get(x, "9999"):
                    first_seen[x] = a["date"]
            n += 1
            rows.append({
                "id": f"liart-{slug}-{n:03d}",
                "quote": text,
                "date": a["date"],
                "year": int(a["date"][:4]),
                "source_type": "LinkedIn article",
                "source_title": a["title"],
                "url": a["url"],
                "locator": f"LinkedIn article, passage {n}",
                "topics": [],
                "series_or_context": a["title"],
            })
    return rows, dropped


HN_PROMO = re.compile(r"\bon ?Amazon\b|click here|>>|<<|free quiz|share the .{0,40}prompt with|PDF version|grab (?:it|the book|Unf)|subscribe|newsletter|originally published", re.I)


def hn_clean(text):
    """Drop the P.S. sign-off block (book links) and the bare dash separators."""
    out = []
    for line in text.split("\n"):
        t = line.strip()
        if re.match(r"^P\.?S\.?\b", t):
            break
        if re.fullmatch(r"[-–—*_ ]+", t):
            continue
        out.append(t[3:] if t.startswith("## ") else line)
    return "\n".join(out)


def hackernoon(earlier_rows):
    """articles.json: his HackerNoon stories (url, date, title, text), read from each story page."""
    src = ROOT / "record" / "sources" / "hackernoon" / "articles.json"
    if not src.exists():
        return [], []
    arts = json.loads(src.read_text(encoding="utf-8"))
    first_seen = {}
    for r in earlier_rows:
        for sh in shingles(r["quote"]):
            if r["date"] < first_seen.get(sh, "9999"):
                first_seen[sh] = r["date"]
    rows, dropped = [], []
    for a in sorted(arts, key=lambda a: (a["date"], a["url"])):
        slug = a["url"].rstrip("/").split("/")[-1]
        units = [None if (u is not None and (HN_PROMO.search(u) or LI_PROMO.search(u) or X_PROMO.search(u))) else u
                 for u in ig_units_text(hn_clean(a["text"]), "\n")]
        n = 0
        for text, _ in ig_group([(u, None) for u in units], "\n"):
            sh = shingles(text)
            if sh and sum(1 for x in sh if first_seen.get(x, "9999") <= a["date"]) / len(sh) >= 0.8:
                dropped.append((slug, "REPOST: " + text[:80].replace("\n", " ")))
                continue
            for x in sh:
                if a["date"] < first_seen.get(x, "9999"):
                    first_seen[x] = a["date"]
            n += 1
            rows.append({
                "id": f"hn-{slug}-{n:03d}",
                "quote": text,
                "date": a["date"],
                "year": int(a["date"][:4]),
                "source_type": "HackerNoon article",
                "source_title": a["title"],
                "url": a["url"],
                "locator": f"HackerNoon article, passage {n}",
                "topics": [],
                "series_or_context": a["title"],
            })
    return rows, dropped


def book_essais(text):
    """Les Essais issues, cleaned from the PDFs: '# Part' and '## SECTION' lines, blank-line paragraphs."""
    blocks, part, sec = [], None, None
    for par in [x.strip() for x in text.split("\n\n") if x.strip()]:
        if par.startswith("## "):
            sec = par[3:].strip().capitalize()
            continue
        if par.startswith("# "):
            part, sec = par[2:].strip(), None
            continue
        blocks.append(((None, part, sec), par))
    return blocks


BOOK_PARSERS = {"identity-tax": book_identity_tax, "ufyt": book_ufyt,
                "les-essais-01": book_essais, "les-essais-02": book_essais, "les-essais-03": book_essais}


def books():
    meta_path = ROOT / "record" / "sources" / "books.json"
    if not meta_path.exists():
        return []
    rows = []
    for key, m in json.loads(meta_path.read_text(encoding="utf-8")).items():
        src = ROOT / "record" / "sources" / "books" / f"{key}.txt"
        if not src.exists():
            print(f"  book text missing, skipped: {src}", file=sys.stderr)
            continue
        blocks = BOOK_PARSERS[key](src.read_text(encoding="utf-8"))
        # chunk() groups by section key; the key here is (part/act, chapter, sub-heading).
        for i, ((grp, chapter, section), pars) in enumerate(chunk(blocks), 1):
            ch = chapter or grp or ""
            locator = f"{m['title']}, {ch}" if ch else m["title"]
            if section:
                locator += f" · {section}"
            rows.append({
                "id": f"book-{key}-{i:03d}",
                "quote": "\n".join(pars),
                "date": m["date"],
                "year": int(m["date"][:4]),
                "source_type": m.get("source_type", "Book"),
                "source_title": m["title"],
                "url": m["url"],
                "locator": locator,
                "topics": [],
                "series_or_context": " · ".join(x for x in (grp, chapter, section) if x),
            })
    return rows


def seal_books(book_rows):
    """Book passages are searchable but never published as a file: they are
    encrypted for the /api/record-books function, which returns only the
    passages matching a search. Needs RECORD_BOOKS_KEY (same value as in Vercel)."""
    import os
    import subprocess
    if not book_rows:
        return "no book texts found in record/sources/books/, sealed file left as it was"
    if not os.environ.get("RECORD_BOOKS_KEY"):
        return "RECORD_BOOKS_KEY not set, sealed file left as it was"
    tmp = ROOT / "record" / ".private" / "books.json"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(book_rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    subprocess.run(["node", str(ROOT / "record" / "seal_books.mjs"), str(tmp), str(SEALED)], check=True)
    tmp.unlink()
    return f"{len(book_rows)} book passages sealed -> {SEALED.relative_to(ROOT)}"


# --------------------------------------------------------------------------- vectors

# Meaning-based search: every passage has an embedding (bge-small-en-v1.5,
# 384 numbers, stored as int8). They are computed in a browser with
# transformers.js (see record/README.md) and kept in sources/vectors.json as
# {id: [hash of the quote, base64 int8]}, so a passage whose text changes
# gets no stale vector.
VECTORS = ROOT / "record" / "sources" / "vectors.json"
PUBLIC_VEC = ROOT / "home" / "record" / "vectors.bin"
BOOK_VEC = ROOT / "api" / "_record" / "book-vectors.bin"
BOOK_VEC_IDS = ROOT / "api" / "_record" / "book-vectors.json"


def quote_hash(text):
    import hashlib
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def write_vectors(public_rows, book_rows):
    import base64
    if not VECTORS.exists():
        return None, "no vectors yet"
    store = json.loads(VECTORS.read_text(encoding="utf-8"))
    dim, vec = store["dim"], store["v"]
    zero = bytes(dim)

    def pack(rows):
        out, missing = bytearray(), 0
        for r in rows:
            h = vec.get(r["id"])
            if h and h[0] == quote_hash(r["quote"]):
                out += base64.b64decode(h[1])
            else:
                out += zero
                missing += 1
        return bytes(out), missing

    pub, pub_missing = pack(public_rows)
    PUBLIC_VEC.write_bytes(pub)
    msg = f"vectors: {len(public_rows) - pub_missing}/{len(public_rows)} passages"
    if book_rows:
        bk, bk_missing = pack(book_rows)
        BOOK_VEC.write_bytes(bk)
        BOOK_VEC_IDS.write_text(json.dumps({"dim": dim, "scale": store["scale"], "ids": [r["id"] for r in book_rows]}), encoding="utf-8")
        msg += f", {len(book_rows) - bk_missing}/{len(book_rows)} book passages"
    meta = {"model": store["model"], "dim": dim, "scale": store["scale"], "file": "vectors.bin", "missing": pub_missing}
    return meta, msg



def record_stats(public_rows, book_rows):
    """Headline numbers for the top of /record. Only counts what is in the record."""
    words = lambda rows: sum(len(r["quote"].split()) for r in rows)
    pub_w, book_w = words(public_rows), words(book_rows)
    srcs = {re.sub(r"[?&]t=\d+s?$", "", r["url"]) for r in public_rows}
    # video time: YouTube videos and Instagram reels that have passages here (Shorts aren't timed)
    secs = 0
    yt_ids = {re.search(r"v=([\w-]+)", r["url"]).group(1) for r in public_rows if r["source_type"] == "YouTube video"}
    for f in (ROOT / "record" / "sources" / "youtube").glob("*.json"):
        v = json.loads(f.read_text(encoding="utf-8"))
        if v.get("id") in yt_ids:
            secs += int(v.get("len") or 0)
    reels = {re.search(r"instagram\.com/(reel/[\w-]+)", r["url"]).group(1) for r in public_rows
             if r["source_type"] == "Instagram reel" and "instagram.com/reel/" in r["url"]}
    posts = json.loads((ROOT / "record" / "sources" / "instagram" / "posts.json").read_text(encoding="utf-8"))
    posts = posts if isinstance(posts, list) else posts.get("posts", [])
    for ig in posts:
        if ig.get("path") in reels:
            secs += float(ig.get("duration") or 0)
    dates = sorted(r["date"] for r in public_rows)
    # every piece he has put out, reposts and promos included: the footprint, not the unique words
    src_dir = ROOT / "record" / "sources"
    def count(path, key):
        x = json.loads((src_dir / path).read_text(encoding="utf-8"))
        return len(x if isinstance(x, list) else x.get(key, []))
    lib = json.loads((ROOT / "library" / "library.json").read_text(encoding="utf-8"))
    published = (sum(1 for e in lib if e["date"] <= TODAY)
                 + len(list((src_dir / "youtube").glob("*.json")))
                 + (src_dir / "youtube" / "shorts.txt").read_text(encoding="utf-8").count("@@ ")
                 + count("instagram/posts.json", "posts") + count("linkedin/posts.json", "posts")
                 + count("linkedin/articles.json", "articles") + count("x/posts.json", "posts")
                 + count("hackernoon/articles.json", "articles")
                 + len(json.loads((src_dir / "books.json").read_text(encoding="utf-8"))))
    return {
        "published": published,
        "words": pub_w + book_w,
        "passages": len(public_rows) + len(book_rows),
        "sources": len(srcs) + len({r["source_title"] for r in book_rows}),
        "video_hours": round(secs / 3600, 1),
        "days": len(set(dates)),
        "first": dates[0],
        "last": dates[-1],
        "reading_hours": round((pub_w + book_w) / 238 / 60),
    }


def main():
    letter_rows, skipped = letters()
    yt_rows, yt_dropped = youtube()
    ig_rows, ig_dropped = instagram(letter_rows + yt_rows)
    sh_rows, sh_dropped = shorts(letter_rows + yt_rows + ig_rows)
    la_rows, la_dropped = linkedin_articles(letter_rows + yt_rows + ig_rows + sh_rows)
    li_rows, li_dropped = linkedin(letter_rows + yt_rows + ig_rows + sh_rows + la_rows)
    x_rows, x_dropped = x_posts(letter_rows + yt_rows + ig_rows + sh_rows + la_rows + li_rows)
    hn_rows, hn_dropped = hackernoon(letter_rows + yt_rows + ig_rows + sh_rows + la_rows + li_rows + x_rows)
    book_rows = books()
    public_rows = letter_rows + yt_rows + ig_rows + sh_rows + li_rows + x_rows + la_rows + hn_rows
    ids = [r["id"] for r in public_rows + book_rows]
    assert len(ids) == len(set(ids)), "duplicate ids"
    public_rows.sort(key=lambda r: (r["date"], r["id"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    vec_meta, vec_msg = write_vectors(public_rows, book_rows)
    OUT.write_text(json.dumps({
        "generated": TODAY,
        "count": len(public_rows),
        "vectors": vec_meta,
        "stats": record_stats(public_rows, book_rows),
        "passages": public_rows,
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(letter_rows)} letter + {len(yt_rows)} YouTube passages -> {OUT.relative_to(ROOT)}")
    print(f"  {len(yt_dropped)} promotional YouTube passages left out")
    print(f"{len(ig_rows)} Instagram passages, {len(ig_dropped)} reposted passages left out")
    print(f"{len(sh_rows)} YouTube Shorts passages, {len(sh_dropped)} left out")
    print(f"{len(li_rows)} LinkedIn passages, {len(li_dropped)} reposted passages left out")
    print(f"{len(la_rows)} LinkedIn article passages, {len(la_dropped)} already said earlier left out")
    print(f"{len(x_rows)} X passages, {len(x_dropped)} reposted passages left out")
    print(f"{len(hn_rows)} HackerNoon passages, {len(hn_dropped)} already said earlier left out")
    if "-v" in sys.argv:
        for sid, q in hn_dropped:
            print(f"    hackernoon {sid}: {q}")
        for sid, q in x_dropped:
            print(f"    x {sid}: {q}")
        for sid, q in li_dropped:
            print(f"    linkedin {sid}: {q}")
        for sid, q in sh_dropped:
            print(f"    short {sid}: {q}")
        for vid, ts, q in yt_dropped:
            print(f"    {vid} {ts}: {q}")
    print(vec_msg)
    print(seal_books(book_rows))
    for slug, why in skipped:
        print(f"  left out {slug}: {why}")


if __name__ == "__main__":
    main()
