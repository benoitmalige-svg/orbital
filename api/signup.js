// api/signup.js  —  POST https://me.benoitmalige.com/api/signup
// One signup door for every free form outside this site (replaces beehiiv):
//   { email, name?, source }   source = free-chapter | quiz | waitlist | newsletter
// Each source adds a fixed Eden tag; the tag starts the matching Eden sequence.
// Only these free tags can be set here (paid tags are set by the Stripe webhook only).
// Called by: book/manuscript pages (free chapter), the letter waitlist page, and
// the Make scenario behind the Tally quiz. Needs EDEN_API_KEY.
import { addContact, setFields } from './_eden.js';

const SOURCES = {
  'free-chapter': ['free chapter new'],
  // Identity Audit, Practice journey (arrived from the 15-minute video: link carries ?journey=practice).
  // 'identity audit' starts the existing follow-up series. Unchanged.
  quiz: ['quiz protocol', 'identity audit'],
  // Identity Audit, Discovery journey (website and every other entry point). Starts the
  // discovery automation instead; the theme tag is added later by /api/diagnosis.
  'quiz-discovery': ['identity audit - discovery'],
  // 15-minute video page, third option ("send me the three ideas"). Starts the video
  // variant of the evergreen Protocol sequence.
  'video-notes': ['video notes'],
  waitlist: ['waitlist'],
  newsletter: [],
};

const EMAIL_RE = /^[^\s@<>()",;:]+@[^\s@<>()",;:]+\.[A-Za-z]{2,}$/;

function allowOrigin(origin) {
  try {
    const host = new URL(origin).hostname;
    return host === 'benoitmalige.com' || host.endsWith('.benoitmalige.com') || host.endsWith('.vercel.app');
  } catch { return false; }
}

// Best-effort rate limiting (per server instance).
const hits = new Map();
function limited(key, max) {
  const now = Date.now();
  const list = (hits.get(key) || []).filter((t) => now - t < 10 * 60 * 1000);
  list.push(now);
  hits.set(key, list);
  if (hits.size > 5000) hits.clear();
  return list.length > max;
}

export default async function handler(req, res) {
  const origin = req.headers.origin || '';
  if (origin && allowOrigin(origin)) {
    res.setHeader('Access-Control-Allow-Origin', origin);
    res.setHeader('Vary', 'Origin');
    res.setHeader('Access-Control-Allow-Methods', 'POST, OPTIONS');
    res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  }
  res.setHeader('Cache-Control', 'no-store');
  if (req.method === 'OPTIONS') return res.status(204).end();
  if (req.method !== 'POST') return res.status(405).json({ ok: false, error: 'method_not_allowed' });
  if (origin && !allowOrigin(origin)) return res.status(403).json({ ok: false, error: 'forbidden' });

  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch { body = {}; } }
  body = body || {};

  // Honeypot: real people never fill this hidden field.
  if (body.company) return res.status(200).json({ ok: true });

  // Tally webhook (the Protocol quiz): pull the email and name out of its fields.
  if (body.eventType === 'FORM_RESPONSE' && body.data && Array.isArray(body.data.fields)) {
    const fields = body.data.fields;
    const emailField = fields.find((f) => f.type === 'INPUT_EMAIL' && f.value) ||
      fields.find((f) => typeof f.value === 'string' && EMAIL_RE.test(f.value.trim()));
    const nameField = fields.find((f) => f.type === 'INPUT_TEXT' && /name/i.test(f.label || '') && f.value);
    const journeyField = fields.find((f) => String(f.label || '').trim().toLowerCase() === 'journey');
    const journey = String((journeyField && journeyField.value) || '').trim().toLowerCase();
    let source = (req.query && req.query.source) || 'quiz';
    if (source === 'quiz' && journey !== 'practice') source = 'quiz-discovery';
    body = {
      email: emailField ? emailField.value : '',
      name: nameField ? String(nameField.value) : undefined,
      source,
      auditJourney: source === 'quiz' ? 'practice' : 'discovery',
    };
  }

  const email = String(body.email || '').trim().toLowerCase();
  const name = typeof body.name === 'string' ? body.name.trim().slice(0, 120) : undefined;
  const source = String(body.source || (req.query && req.query.source) || 'newsletter');
  if (email.length > 254 || !EMAIL_RE.test(email)) return res.status(400).json({ ok: false, error: 'invalid_email' });
  if (!Object.prototype.hasOwnProperty.call(SOURCES, source)) return res.status(400).json({ ok: false, error: 'unknown_source' });

  const ip = String(req.headers['x-forwarded-for'] || '').split(',')[0].trim() || 'unknown';
  if (limited('ip:' + ip, 20) || limited('em:' + email, 5)) return res.status(429).json({ ok: false, error: 'too_many_requests' });

  try {
    await addContact(email, { name: name || undefined, tags: SOURCES[source] });
    if (body.origin) {
      // Attribution: where this lead first came from (utm source-campaign, or referrer).
      try { await setFields(email, { lead_source: String(body.origin).slice(0, 120), lead_source_at: new Date().toISOString(), lead_entry: source }); }
      catch (e) { console.error('lead source field', e.message); }
    }
    if (body.auditJourney) {
      // Lets /api/diagnosis pick the right report even if Make doesn't pass the hidden field.
      try { await setFields(email, { audit_journey: body.auditJourney, audit_journey_at: new Date().toISOString() }); }
      catch (e) { console.error('audit journey field', e.message); }
    }
    return res.status(200).json({ ok: true });
  } catch (err) {
    console.error('signup: eden failed', source, err);
    return res.status(502).json({ ok: false, error: 'subscribe_failed' });
  }
}
