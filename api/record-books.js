// api/record-books.js
// Book search for www.benoitmalige.com/record.
// The books are searchable, but the full text is never published: the book
// passages live encrypted in api/_record/books.enc, and this endpoint returns
// only the few passages that match one search. Needs RECORD_BOOKS_KEY.
//
// GET /api/record-books?q=fear+of+quitting  ->  { ok, passages: [...] }
import { createDecipheriv } from 'node:crypto';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import MiniSearch from './_record/minisearch.mjs';

const MAX_RESULTS = 8;          // passages returned per search
const MIN_QUERY = 3;            // characters
const WINDOW_MS = 10 * 60 * 1000;
const MAX_PER_IP = 120;         // searches per IP per window (per server instance)

const STOP = new Set(('a about above after again against all am an and any are as at be because been before being below between both but by can could did do does doing down during each few for from further had has have having he her here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not now of off on once only or other our ours ourselves out over own same she should so some such than that the their theirs them themselves then there these they this those through to too under until up very was we were what when where which while who whom why will with would you your yours yourself yourselves im ive youre dont doesnt isnt its thats').split(' '));
const norm = (s) => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[’']/g, '');

let index = null;
let byId = null;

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
}

const hits = new Map();
function limited(ip) {
  const now = Date.now();
  const list = (hits.get(ip) || []).filter((t) => now - t < WINDOW_MS);
  list.push(now);
  hits.set(ip, list);
  if (hits.size > 5000) hits.clear();
  return list.length > MAX_PER_IP;
}

export default async function handler(req, res) {
  if (req.method !== 'GET') return res.status(405).json({ ok: false, error: 'method_not_allowed' });
  const q = String((req.query && req.query.q) || '').slice(0, 200).trim();
  if (q.length < MIN_QUERY) return res.status(200).json({ ok: true, passages: [] });
  const ip = String(req.headers['x-forwarded-for'] || '').split(',')[0].trim() || 'unknown';
  if (limited(ip)) return res.status(429).json({ ok: false, error: 'too_many_searches' });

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

  const passages = found.slice(0, MAX_RESULTS).map((h) => ({ ...byId.get(h.id), score: h.score, terms: h.terms }));
  res.setHeader('Cache-Control', 'public, s-maxage=86400, stale-while-revalidate=604800');
  return res.status(200).json({ ok: true, passages, more: found.length > MAX_RESULTS });
}
