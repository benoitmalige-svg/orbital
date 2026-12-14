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


BOOK_PARSERS = {"identity-tax": book_identity_tax, "ufyt": book_ufyt}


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
                "source_type": "Book",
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


def main():
    letter_rows, skipped = letters()
    yt_rows, yt_dropped = youtube()
    book_rows = books()
    public_rows = letter_rows + yt_rows
    ids = [r["id"] for r in public_rows + book_rows]
    assert len(ids) == len(set(ids)), "duplicate ids"
    public_rows.sort(key=lambda r: (r["date"], r["id"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "generated": TODAY,
        "count": len(public_rows),
        "passages": public_rows,
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(letter_rows)} letter + {len(yt_rows)} YouTube passages -> {OUT.relative_to(ROOT)}")
    print(f"  {len(yt_dropped)} promotional YouTube passages left out")
    if "-v" in sys.argv:
        for vid, ts, q in yt_dropped:
            print(f"    {vid} {ts}: {q}")
    print(seal_books(book_rows))
    for slug, why in skipped:
        print(f"  left out {slug}: {why}")


if __name__ == "__main__":
    main()
