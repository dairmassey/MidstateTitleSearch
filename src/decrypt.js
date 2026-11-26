// Unlocks data/records.enc (written by scripts/encrypt-data.mjs) in the browser.
function fromBase64(text) {
  return Uint8Array.from(atob(text), ch => ch.charCodeAt(0));
}

export async function decryptRecords(envelope, password) {
  const base = await crypto.subtle.importKey(
    'raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveKey'],
  );
  const key = await crypto.subtle.deriveKey(
    {name: 'PBKDF2', salt: fromBase64(envelope.salt), iterations: envelope.iter, hash: 'SHA-256'},
    base, {name: 'AES-GCM', length: 256}, false, ['decrypt'],
  );
  // A wrong password fails the AES-GCM integrity check and throws here.
  const plain = await crypto.subtle.decrypt(
    {name: 'AES-GCM', iv: fromBase64(envelope.iv)}, key, fromBase64(envelope.data),
  );
  return new TextDecoder().decode(plain);
}
