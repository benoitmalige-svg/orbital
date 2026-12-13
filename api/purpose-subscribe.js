// api/purpose-subscribe.js
// Signup endpoint for the free Purpose essay (me.benoitmalige.com/purpose).
// Adds the email to Eden with the "identity-tax-purpose" tag, which starts the
// Eden "Purpose – essay delivery" email (the PDF). Needs EDEN_API_KEY.
import { addContact, getContact, removeTags, tagNames, setFields, startAutomation } from './_eden.js';

const SOURCE = 'identity-tax-purpose';
const PURPOSE_AUTOMATION = '6a99dc08-7e7f-487d-a890-1cea9fd65330'; // Purpose page signup -> essay + follow-ups

// Best-effort rate limiting (per server instance).
const WINDOW_MS = 10 * 60 * 1000;
const MAX_PER_IP = 5;
const MAX_PER_EMAIL = 3;
const hits = new Map();
function limited(key, max) {
  const now = Date.now();
  const list = (hits.get(key) || []).filter((t) => now - t < WINDOW_MS);
  list.push(now);
  hits.set(key, list);
  if (hits.size > 5000) hits.clear();
  return list.length > max;
}

const EMAIL_RE = /^[^\s@<>()",;:]+@[^\s@<>()",;:]+\.[A-Za-z]{2,}$/;

function sameSite(req) {
  const origin = req.headers.origin || req.headers.referer || '';
  const host = req.headers['x-forwarded-host'] || req.headers.host || '';
  try { return !!origin && new URL(origin).host === host; } catch (e) { return false; }
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (req.method !== 'POST') return res.status(405).json({ ok: false, error: 'method_not_allowed' });
  if (!sameSite(req)) return res.status(403).json({ ok: false, error: 'forbidden' });

  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch (e) { body = {}; } }
  const email = String((body && body.email) || '').trim().toLowerCase();
  if (email.length > 254 || !EMAIL_RE.test(email)) {
    return res.status(400).json({ ok: false, error: 'invalid_email' });
  }

  const ip = String(req.headers['x-forwarded-for'] || '').split(',')[0].trim() || 'unknown';
  if (limited('ip:' + ip, MAX_PER_IP) || limited('em:' + email, MAX_PER_EMAIL)) {
    return res.status(429).json({ ok: false, error: 'too_many_requests' });
  }

  try {
    // Re-adding the tag restarts the Eden "Purpose – essay delivery" email,
    // so someone who asks again gets the essay again.
    const existing = await getContact(email).catch(() => null);
    if (tagNames(existing).includes(SOURCE)) {
      await removeTags(email, [SOURCE]).catch((e) => console.error('purpose-subscribe: untag failed', e));
    }
    await addContact(email, { tags: [SOURCE] });
    // The tag alone doesn't start Eden's tag-triggered emails when it's added through the API
    // (checked Dec 13: tagged, nothing sent), so start the delivery automation directly.
    await startAutomation(PURPOSE_AUTOMATION, email).catch((e) => console.error('purpose-subscribe: automation failed', e));
    // Where they asked for it from (book, essay, ...), first one wins.
    const from = String((body && body.from) || '').replace(/[^a-z0-9_-]/gi, '').slice(0, 40);
    if (from && !(existing && existing.fields && existing.fields.purpose_source)) {
      await setFields(email, { purpose_source: from }).catch((e) => console.error('purpose-subscribe: field failed', e));
    }
    return res.status(200).json({ ok: true });
  } catch (err) {
    console.error('purpose-subscribe error', err);
    return res.status(502).json({ ok: false, error: 'upstream_error' });
  }
}
