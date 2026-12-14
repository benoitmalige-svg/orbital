// Encrypts the book passages so only the search function can read them.
//   RECORD_BOOKS_KEY=<base64 32 bytes> node record/seal_books.mjs <in.json> <out.enc>
// Output: 12-byte IV + 16-byte GCM tag + ciphertext, base64.
import { createCipheriv, randomBytes } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';

const key = Buffer.from(process.env.RECORD_BOOKS_KEY || '', 'base64');
if (key.length !== 32) { console.error('RECORD_BOOKS_KEY must be 32 bytes, base64'); process.exit(1); }
const [inPath, outPath] = process.argv.slice(2);
const iv = randomBytes(12);
const c = createCipheriv('aes-256-gcm', key, iv);
const body = Buffer.concat([c.update(readFileSync(inPath)), c.final()]);
writeFileSync(outPath, Buffer.concat([iv, c.getAuthTag(), body]).toString('base64'));
