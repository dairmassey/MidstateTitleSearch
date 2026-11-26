#!/usr/bin/env node
// Encrypts the master spreadsheet into data/records.enc for the search site.
// Usage: npm run encrypt   (asks for the site password; nothing is echoed or saved)
// Only the encrypted file is committed and published. The plain CSV stays local.
import {readFileSync, writeFileSync, mkdirSync} from 'node:fs';
import {webcrypto as crypto} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {dirname, join} from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const SOURCE = join(root, 'BE-2021wiki/wiki/examinees_all.csv');
const TARGET = join(root, 'data/records.enc');
export const ITERATIONS = 600000;

function ask(prompt) {
  return new Promise((resolve, reject) => {
    const input = process.stdin;
    if (!input.isTTY) return reject(new Error('Run this in a terminal so the password can be typed.'));
    process.stdout.write(prompt);
    input.setRawMode(true);
    input.resume();
    input.setEncoding('utf8');
    let value = '';
    const onData = chunk => {
      for (const ch of chunk) {
        if (ch === '\r' || ch === '\n') {
          input.setRawMode(false);
          input.pause();
          input.off('data', onData);
          process.stdout.write('\n');
          return resolve(value);
        }
        if (ch === '\u0003') process.exit(130);
        if (ch === '\u007f') value = value.slice(0, -1);
        else value += ch;
      }
    };
    input.on('data', onData);
  });
}

const b64 = bytes => Buffer.from(bytes).toString('base64');

async function main() {
  let password = process.env.SITE_PASSWORD;
  if (!password) {
    password = await ask('Site password: ');
    if ((await ask('Repeat password: ')) !== password) throw new Error('Passwords do not match.');
  }
  if (!password) throw new Error('Password is empty.');
  if (password.length < 12) console.warn('Note: short passwords are easy to guess offline.');

  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveKey']);
  const key = await crypto.subtle.deriveKey(
    {name: 'PBKDF2', salt, iterations: ITERATIONS, hash: 'SHA-256'},
    base, {name: 'AES-GCM', length: 256}, false, ['encrypt'],
  );
  const plain = readFileSync(SOURCE);
  const sealed = await crypto.subtle.encrypt({name: 'AES-GCM', iv}, key, plain);
  mkdirSync(dirname(TARGET), {recursive: true});
  writeFileSync(TARGET, JSON.stringify({v: 1, iter: ITERATIONS, salt: b64(salt), iv: b64(iv), data: b64(new Uint8Array(sealed))}));
  const rows = plain.toString('utf8').trim().split('\n').length - 1;
  console.log(`Encrypted ${rows} records -> data/records.enc`);
}

main().catch(error => {
  console.error(error.message);
  process.exit(1);
});
