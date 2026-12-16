// api/record-books.js
// Book search for www.benoitmalige.com/record.
// The books are searchable, but the full text is never published: the book
// passages live encrypted in api/_record/books.enc, and this endpoint returns
// only the few passages that match one search. Needs RECORD_BOOKS_KEY.
//
// GET /api/record-books?q=fear+of+quitting  ->  { ok, passages: [...] }
// With &v=<base64 int8 query vector> the passages closest in meaning are
// returned too (each with "sim", the cosine similarity), still at most 8.
import { createDecipheriv } from 'node:crypto';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import MiniSearch from './_record/minisearch.js';

const MAX_RESULTS = 12;          // passages returned per search
const MIN_QUERY = 3;            // characters

const STOP = new Set(('a about above after again against all am an and any are as at be because been before being below between both but by can could did do does doing down during each few for from further had has have having he her here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not now of off on once only or other our ours ourselves out over own same she should so some such than that the their theirs them themselves then there these they this those through to too under until up very was we were what when where which while who whom why will with would you your yours yourself yourselves im ive youre dont doesnt isnt its thats').split(' '));
const norm = (s) => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[’']/g, '');

let index = null;
let byId = null;
let bookVec = null;   // { ids, dim, scale, data: Int8Array }

function load() {
  if (index) return;
  const key = Buffer.from(process.env.RECORD_BOOKS_KEY || '', 'base64');
  if (key.length !== 32) throw new Error('RECORD_BOOKS_KEY missing');
  const raw = Buffer.from(readFileSync(path.join(process.cwd(), 'api', '_record', 'books.enc'), 'utf8'), 'base64');
  const d = createDecipheriv('aes-256-gcm', key, raw.subarray(0, 12));
  d.setAuthTag(raw.subarray(12, 28));
  const rows = JSON.parse(Buffer.concat([d.update(raw.subarray(28)), d.final()]).toString('utf8'));
  byId = new Map(rows.map((r) => [r.id, r]));
  index = new MiniSearch({
    fields: ['quote', 'source_title', 'context'],
    extractField: (r, f) => (f === 'context' ? `${r.series_or_context} ${r.locator}` : r[f]),
    processTerm: (t) => { t = norm(t); return t.length < 2 || STOP.has(t) ? null : t; },
  });
  index.addAll(rows);
  try {
    const meta = JSON.parse(readFileSync(path.join(process.cwd(), 'api', '_record', 'book-vectors.json'), 'utf8'));
    const buf = readFileSync(path.join(process.cwd(), 'api', '_record', 'book-vectors.bin'));
    bookVec = { ...meta, data: new Int8Array(buf.buffer, buf.byteOffset, buf.length) };
  } catch (e) { bookVec = null; }
}

const SEM_MIN = 0.62;   // below this a book passage is not close enough in meaning

function semantic(v64) {
  if (!bookVec || !v64) return [];
  const q = new Int8Array(Buffer.from(v64, 'base64'));
  const { dim, scale, ids, data } = bookVec;
  if (q.length !== dim) return [];
  const div = scale * scale;
  const out = [];
  for (let i = 0; i < ids.length; i++) {
    let s = 0;
    const o = i * dim;
    for (let k = 0; k < dim; k++) s += q[k] * data[o + k];
    s /= div;
    out.push({ id: ids[i], sim: s });
  }
  return out.sort((a, b) => b.sim - a.sim);
}

export default async function handler(req, res) {
  if (req.method !== 'GET') return res.status(405).json({ ok: false, error: 'method_not_allowed' });
  const q = String((req.query && req.query.q) || '').slice(0, 200).trim();
  const hasVec = !!(req.query && req.query.v);
  if (q.length < MIN_QUERY && !hasVec) return res.status(200).json({ ok: true, passages: [] });

  try { load(); } catch (e) {
    console.error('record-books load failed', e.message);
    return res.status(503).json({ ok: false, error: 'unavailable' });
  }

  const phrases = (q.match(/"([^"]+)"/g) || []).map((s) => norm(s.slice(1, -1)));
  let found = index.search(q.replace(/"/g, ' '), {
    prefix: (t) => t.length > 3,
    fuzzy: (t) => (t.length > 5 ? 0.15 : 0),
    boost: { source_title: 1.5, context: 1.5 },
  });
  if (phrases.length) found = found.filter((h) => phrases.every((p) => norm(byId.get(h.id).quote).includes(p)));

  const v64 = String((req.query && req.query.v) || '').slice(0, 1024);
  const sem = phrases.length ? [] : semantic(v64);
  const simOf = new Map(sem.map((s) => [s.id, s.sim]));
  // Closest in meaning first, then the best word matches, never more than MAX_RESULTS.
  const order = [];
  sem.filter((s) => s.sim >= SEM_MIN).slice(0, 9).forEach((s) => order.push(s.id));
  found.forEach((h) => { if (order.length < MAX_RESULTS && !order.includes(h.id)) order.push(h.id); });
  const lex = new Map(found.map((h) => [h.id, h]));
  const passages = order.slice(0, MAX_RESULTS).map((id) => {
    const h = lex.get(id);
    return { ...byId.get(id), score: h ? h.score : 0, terms: h ? h.terms : [], sim: simOf.has(id) ? simOf.get(id) : null };
  });
  res.setHeader('Cache-Control', 'public, s-maxage=86400, stale-while-revalidate=604800');
  return res.status(200).json({ ok: true, passages, more: found.length > MAX_RESULTS });
}
