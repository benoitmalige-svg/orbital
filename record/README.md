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
8 matching passages per search (rate-limited per IP). The page merges those
with the letter results. To rebuild the books, put the two `.txt` files in
`record/sources/books/` and run the builder with `RECORD_BOOKS_KEY` set to the
same value as in Vercel. Without the files or the key, the sealed file is left
as it is.

YouTube and Instagram will add `record/sources/youtube/` and
`record/sources/instagram/`, one raw file per video or post.

## A row

```json
{ "id", "quote", "date": "YYYY-MM-DD", "year", "source_type", "source_title",
  "url", "locator", "topics": [], "series_or_context" }
```

`source_type` is one of: Letter · Book · Instagram reel · Instagram carousel ·
Instagram post · YouTube video.

## Rules

- A quote is his exact words. The builder only removes markdown syntax and
  joins the book PDF's line wraps; it never rewrites, merges or tidies text.
- A passage is a few paragraphs in order, roughly 45–150 words, never across a
  heading. Fragments under 8 words are left out.
- Every row has its original publication date and a link to the source.
- Old views stay in, even when he has since changed his mind.

Search runs in the browser with MiniSearch 7.2.0 (MIT, © Luca Ongaro),
vendored as `home/record/minisearch.js`.
