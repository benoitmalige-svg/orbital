// Shared Eden store API helper (replaces the old beehiiv calls).
// Needs EDEN_API_KEY in the Vercel environment (Eden → Settings → API → Generate key).
// Docs: https://eden.so/developers/store-reference/

const BASE = 'https://api.eden.so/store-app/v1';

async function call(method, path, body) {
  const key = process.env.EDEN_API_KEY;
  if (!key) throw new Error('EDEN_API_KEY is not set');
  const resp = await fetch(BASE + path, {
    method,
    headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await resp.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  return { ok: resp.ok, status: resp.status, data };
}

// Adds the person to the Eden list if new, then adds the tags.
// Adding a tag starts any live Eden sequence that starts on that tag.
export async function addContact(email, { name, tags = [] } = {}) {
  const body = { email };
  if (name) body.name = name;
  if (tags.length) body.tags = tags;
  const r = await call('POST', '/email-contacts', body);
  if (!r.ok) throw new Error(`Eden add contact failed (${r.status}): ${JSON.stringify(r.data)}`);
  return r.data;
}

// Merges custom fields into the contact (null removes a field).
export async function setFields(email, fields) {
  const r = await call('PATCH', `/email-contacts/${encodeURIComponent(email)}`, { fields });
  if (!r.ok) throw new Error(`Eden set fields failed (${r.status}): ${JSON.stringify(r.data)}`);
  return r.data;
}

// Returns the contact ({ email, name, status, tags, fields, ... }) or null.
export async function getContact(email) {
  const r = await call('GET', `/email-contacts/${encodeURIComponent(email)}`);
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`Eden get contact failed (${r.status}): ${JSON.stringify(r.data)}`);
  const d = r.data || {};
  return d.contact || d.data || d;
}

// Gives free access to an Eden product (no sale counted).
export async function grantAccess(email, productId, { name, sendEmail = false } = {}) {
  const body = { product: productId, email, send_email: sendEmail };
  if (name) body.name = name;
  const r = await call('POST', '/customers', body);
  if (!r.ok) throw new Error(`Eden grant access failed (${r.status}): ${JSON.stringify(r.data)}`);
  return r.data;
}

export async function removeTags(email, tags) {
  const r = await call('POST', '/email-contacts/remove-tags', { email, tags });
  if (!r.ok) throw new Error(`Eden remove tags failed (${r.status}): ${JSON.stringify(r.data)}`);
  return r.data;
}

export function tagNames(contact) {
  return ((contact && contact.tags) || []).map((t) => (typeof t === 'string' ? t : t && t.name)).filter(Boolean);
}

export async function startAutomation(automationId, email) {
  const r = await call('POST', `/email-automations/${automationId}/contacts`, { email });
  if (!r.ok) throw new Error(`Eden start automation failed (${r.status}): ${JSON.stringify(r.data)}`);
  return r.data;
}
