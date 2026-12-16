# The record

A searchable, dated record of everything Benoît has said in public, quoted
verbatim. The page is `home/record/index.html`, served at
`www.benoitmalige.com/record`.

## Rebuild

    python3 record/build_record.py

This writes `home/record/index.json` (letter passages, public) and
`api/_record/books.enc` (book passages, encrypted) from:

| Source  | Raw file(s)                          | Notes |
|---------|--------------------------------------|-------|
| Letters | `library/library.json`               | Leaves out letters tagged only "Announcements & offers", and `hidden` letters until their date. |
| Books   | `record/sources/books/<key>.txt` (not committed) + `record/sources/books.json` | Split by act/part, chapter and sub-heading. The Identity Tax's closing "The Investigation Continues" (an offer) is left out. |

### Books are searchable, not readable in full

The book texts are never committed or served. The builder encrypts the book
passages (AES-256-GCM, key in `RECORD_BOOKS_KEY`) into `api/_record/books.enc`,
and `/api/record-books?q=...` decrypts them on the server and returns at most
8 matching passages per search. The page merges those
with the letter results. To rebuild the books, put the two `.txt` files in
`record/sources/books/` and run the builder with `RECORD_BOOKS_KEY` set to the
same value as in Vercel. Without the files or the key, the sealed file is left
as it is.

| YouTube | `record/sources/youtube/<video id>.json` | The transcript exactly as YouTube's "Show transcript" panel shows it, with timestamps, read in the browser. All 23 long videos have only YouTube's automatic captions, so their passages carry `"transcript": "auto"` and the page marks them "auto captions". Non-speech tags such as `[music]` are removed. Passages that pitch an offer (books, Les Essais, "comment X and I'll send it") are left out, and so are passages repeated from an earlier video (a re-upload), matched on 6-word runs. |
| Instagram | `record/sources/instagram/posts.json` | One entry per post from Aug 2024 on, read through Eden: the caption as written, the slide text of carousels, text written on screen, and the reel's speech from Instagram's automatic transcript (`"transcript": "auto"`, marked "auto captions"). Hashtags at the end of a line and lines that ask for a comment, a DM or a click, or pitch a product, are left out, and no passage runs across the gap. All-caps diagram labels on slides are dropped and slide line wraps joined. Passages repeated from an earlier post, letter or video (a repost) are left out, matched on 6-word runs. Reels where the audio is music or someone else speaking, pure reposts, book-launch announcements and one-word captions, were not saved. Book excerpts he posted on Instagram are kept and labelled with their chapter. For 77 reels that had no Instagram transcript, the speech was transcribed from the reel link on free, no-signup sites (Supadata, ShortsIntel, GetTheScript) and saved as `"transcribed"` with `"transcribed_by"`; these passages carry `"transcript": "auto"` and the locator "Instagram reel, transcribed", and the page marks them "transcribed from audio". The tools' text is kept as given, including the odd repeated phrase where they joined audio chunks; only the sites' own sign-up footer is removed. Two reels whose audio is a Spanish song, not him, were left out, and 7 reels were not transcribed because the free site started asking for a bot check. |
| YouTube Shorts | `record/sources/youtube/shorts.txt` | All 149 Shorts on the channel were read in the browser: the auto-caption transcript (`"transcript": "auto"`) and the description. Only the parts not already in the record are saved, since most Shorts are cut from letters, long videos or reels: `@@ id \| date \| title`, then `T ` lines (captions) and `D ` lines (description). Calls to comment, hashtag lists and caption-panel leftovers were removed by hand; the same promo and 6-word repost rules as above then run again. Dates are the ones YouTube shows. |
| LinkedIn | `record/sources/linkedin/posts.json` | Every post on his LinkedIn activity feed (Jun 2025 on), read in the browser with "...more" expanded; long posts were re-read on their own page so none is cut. The date comes from the post's activity id. Lines asking for a repost or a follow, link pointers and hashtags are left out, and so are passages already said earlier in a letter, video or reel (most of the 2025 posts repeat earlier writing), matched on 6-word runs. |
| LinkedIn articles | `record/sources/linkedin/articles.json` | All 37 articles on his LinkedIn (Jun 2024 to Oct 2026), read in the browser, with the title, byline and date header removed. Most repeat his letters, so only passages not said earlier are kept. |
| HackerNoon articles | `record/sources/hackernoon/articles.json` | All 69 stories on hackernoon.com/u/benoitmalige (Apr 2024 to Mar 2026), read from each story page in the browser. The P.S. book links and other promotional lines are left out. Most repeat his letters, so only passages not said earlier are kept. Text is kept as HackerNoon published it, including a few words run together around italics. |
| X | `record/sources/x/posts.json` | His posts on X (@ABrainArchitect), read in the browser from a month-by-month search for "from:ABrainArchitect" (posts from Feb 2024 to Mar 2025 and from Sep 2026 on; none in between), long posts opened in full. Threads and replies are kept and labelled ("X thread", "X reply to @…"). Image-only posts, links and pitches are left out, and so are passages said earlier elsewhere. |


To refresh YouTube: open each new video, click "...more" → "Show transcript", and save the panel's segments as `[timestamp, text]` pairs in a new file like the others (fields: id, title, publish, len, desc, kind, segs).

## A row

```json
{ "id", "quote", "date": "YYYY-MM-DD", "year", "source_type", "source_title",
  "url", "locator", "topics": [], "series_or_context", "transcript"? }
```

`source_type` is one of: Letter · Book · Instagram reel · Instagram carousel ·
Instagram post · YouTube video · YouTube Short · LinkedIn post · LinkedIn article · X post · HackerNoon article.

## Rules

- A quote is his exact words. The builder only removes markdown syntax and
  joins the book PDF's line wraps; it never rewrites, merges or tidies text.
- A passage is a few paragraphs in order, roughly 45–150 words, never across a
  heading. Fragments under 8 words are left out.
- Every row has its original publication date and a link to the source.
- Old views stay in, even when he has since changed his mind.

Search runs in the browser with MiniSearch 7.2.0 (MIT, © Luca Ongaro),
vendored as `home/record/minisearch.js`.

## Search by meaning

Every passage (and every book passage) has a meaning vector from `Xenova/bge-small-en-v1.5`, stored as int8 (scale 360) in `record/sources/vectors.json` as `{id: [first 10 hex of sha1(quote), base64]}`. The build writes them to `home/record/vectors.bin` (public passages, in `index.json` order) and `api/_record/book-vectors.bin` + `book-vectors.json` (read only by `/api/record-books`). A passage whose text changed has no vector until it is recomputed; the build prints how many are missing.

The page loads the same model in the visitor's browser (transformers.js from jsDelivr) on the first search, embeds the question with the prefix "Represent this sentence for searching relevant passages: ", and ranks by cosine similarity: shown if ≥ 0.62 (≥ 0.56 when the words also match), closeness shown as 0.55 → 0% to 0.90 → 100%. One result per source, spread across kinds of source. Book passages are scored on the server from the query vector, so the book text still never leaves it.

To add vectors for new passages: open the preview `/home/record/` page, load the model in the console (`(await import('https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2')).pipeline('feature-extraction','Xenova/bge-small-en-v1.5',{dtype:'q8'})`), embed each new quote with `{pooling:'cls', normalize:true}`, multiply by 360, round and clip to ±127, and add them to `vectors.json` under their id with the quote hash.
