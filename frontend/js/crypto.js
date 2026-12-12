// Real Client-Side End-to-End Encryption (ECDH P-256 + SHA-256 + AES-256-GCM + PBKDF2)
const KEY_STORAGE_PREFIX = "pulsehire_e2ee_";

function bufToB64(buf) {
  const bytes = new Uint8Array(buf);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function b64ToBuf(b64) {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes.buffer;
}

function assertWebCrypto() {
  if (!window.crypto || !window.crypto.subtle) {
    throw new Error("Web Crypto API requires a secure context (http://localhost or https).");
  }
}

async function deriveWrappingKey(password, saltB64) {
  assertWebCrypto();
  const enc = new TextEncoder();
  const baseKey = await crypto.subtle.importKey(
    "raw",
    enc.encode(password),
    "PBKDF2",
    false,
    ["deriveKey"]
  );
  return crypto.subtle.deriveKey(
    {
      name: "PBKDF2",
      salt: b64ToBuf(saltB64),
      iterations: 100000,
      hash: "SHA-256",
    },
    baseKey,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"]
  );
}

export async function generateUserE2EEBundle(password) {
  assertWebCrypto();
  const keyPair = await crypto.subtle.generateKey(
    { name: "ECDH", namedCurve: "P-256" },
    true,
    ["deriveKey", "deriveBits"]
  );
  const pubJwk = await crypto.subtle.exportKey("jwk", keyPair.publicKey);
  const privJwk = await crypto.subtle.exportKey("jwk", keyPair.privateKey);

  const vaultRaw = crypto.getRandomValues(new Uint8Array(32));
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const saltB64 = bufToB64(salt.buffer);

  const wrappingKey = await deriveWrappingKey(password, saltB64);

  const ivPriv = crypto.getRandomValues(new Uint8Array(12));
  const encPriv = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv: ivPriv },
    wrappingKey,
    new TextEncoder().encode(JSON.stringify(privJwk))
  );

  const ivVault = crypto.getRandomValues(new Uint8Array(12));
  const encVault = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv: ivVault },
    wrappingKey,
    vaultRaw.buffer
  );

  // Cache unwrapped session keys in sessionStorage for current browser session
  sessionStorage.setItem(KEY_STORAGE_PREFIX + "priv_jwk", JSON.stringify(privJwk));
  sessionStorage.setItem(KEY_STORAGE_PREFIX + "pub_jwk", JSON.stringify(pubJwk));
  sessionStorage.setItem(KEY_STORAGE_PREFIX + "vault_b64", bufToB64(vaultRaw.buffer));

  return {
    public_key_jwk: JSON.stringify(pubJwk),
    encrypted_private_key: JSON.stringify({ iv: bufToB64(ivPriv.buffer), ciphertext: bufToB64(encPriv) }),
    encrypted_vault_key: JSON.stringify({ iv: bufToB64(ivVault.buffer), ciphertext: bufToB64(encVault) }),
    key_salt: saltB64,
  };
}

export async function unlockUserKeys(password, user) {
  if (!user.encrypted_private_key || !user.key_salt) return false;
  assertWebCrypto();
  const wrappingKey = await deriveWrappingKey(password, user.key_salt);

  const privObj = JSON.parse(user.encrypted_private_key);
  const privPlainBuf = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: b64ToBuf(privObj.iv) },
    wrappingKey,
    b64ToBuf(privObj.ciphertext)
  );
  const privJwkStr = new TextDecoder().decode(privPlainBuf);

  const vaultObj = JSON.parse(user.encrypted_vault_key);
  const vaultPlainBuf = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: b64ToBuf(vaultObj.iv) },
    wrappingKey,
    b64ToBuf(vaultObj.ciphertext)
  );

  sessionStorage.setItem(KEY_STORAGE_PREFIX + "priv_jwk", privJwkStr);
  sessionStorage.setItem(KEY_STORAGE_PREFIX + "pub_jwk", user.public_key_jwk || "");
  sessionStorage.setItem(KEY_STORAGE_PREFIX + "vault_b64", bufToB64(vaultPlainBuf));
  return true;
}

export function hasUnlockedKeys() {
  return Boolean(
    sessionStorage.getItem(KEY_STORAGE_PREFIX + "priv_jwk") &&
      sessionStorage.getItem(KEY_STORAGE_PREFIX + "vault_b64")
  );
}

export function clearE2EEKeys() {
  sessionStorage.removeItem(KEY_STORAGE_PREFIX + "priv_jwk");
  sessionStorage.removeItem(KEY_STORAGE_PREFIX + "pub_jwk");
  sessionStorage.removeItem(KEY_STORAGE_PREFIX + "vault_b64");
}

async function getVaultKey() {
  const vaultB64 = sessionStorage.getItem(KEY_STORAGE_PREFIX + "vault_b64");
  if (!vaultB64) return null;
  return crypto.subtle.importKey(
    "raw",
    b64ToBuf(vaultB64),
    { name: "AES-GCM" },
    false,
    ["encrypt", "decrypt"]
  );
}

export async function encryptVaultText(plaintext) {
  if (!plaintext) return "";
  const vaultKey = await getVaultKey();
  if (!vaultKey) throw new Error("E2EE Vault key is locked. Please re-login.");
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    vaultKey,
    new TextEncoder().encode(plaintext)
  );
  return JSON.stringify({ iv: bufToB64(iv.buffer), ciphertext: bufToB64(ct) });
}

export async function decryptVaultText(payloadStr) {
  if (!payloadStr) return "";
  try {
    const vaultKey = await getVaultKey();
    if (!vaultKey) return "[Locked — re-login to decrypt vault]";
    const obj = JSON.parse(payloadStr);
    const plainBuf = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: b64ToBuf(obj.iv) },
      vaultKey,
      b64ToBuf(obj.ciphertext)
    );
    return new TextDecoder().decode(plainBuf);
  } catch {
    return "[Encrypted note — unable to decrypt with current key]";
  }
}

async function deriveSharedAesKey(peerPubJwkStr) {
  const privJwkStr = sessionStorage.getItem(KEY_STORAGE_PREFIX + "priv_jwk");
  if (!privJwkStr) throw new Error("E2EE Private Key is locked. Please log in again.");

  const myPrivKey = await crypto.subtle.importKey(
    "jwk",
    JSON.parse(privJwkStr),
    { name: "ECDH", namedCurve: "P-256" },
    false,
    ["deriveBits"]
  );
  const peerPubKey = await crypto.subtle.importKey(
    "jwk",
    JSON.parse(peerPubJwkStr),
    { name: "ECDH", namedCurve: "P-256" },
    false,
    []
  );
  const sharedBits = await crypto.subtle.deriveBits(
    { name: "ECDH", public: peerPubKey },
    myPrivKey,
    256
  );
  const hashedKey = await crypto.subtle.digest("SHA-256", sharedBits);
  return crypto.subtle.importKey(
    "raw",
    hashedKey,
    { name: "AES-GCM" },
    false,
    ["encrypt", "decrypt"]
  );
}

export async function encryptDirectMessage(recipientPubJwkStr, plaintext) {
  const aesKey = await deriveSharedAesKey(recipientPubJwkStr);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    aesKey,
    new TextEncoder().encode(plaintext)
  );
  return {
    ciphertext_b64: bufToB64(ct),
    iv_b64: bufToB64(iv.buffer),
    sender_public_key_jwk: sessionStorage.getItem(KEY_STORAGE_PREFIX + "pub_jwk") || "",
  };
}

export async function decryptDirectMessage(peerPubJwkStr, ciphertextB64, ivB64) {
  try {
    const aesKey = await deriveSharedAesKey(peerPubJwkStr);
    const plainBuf = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: b64ToBuf(ivB64) },
      aesKey,
      b64ToBuf(ciphertextB64)
    );
    return new TextDecoder().decode(plainBuf);
  } catch {
    return "[E2EE Ciphertext — key mismatch or locked session]";
  }
}

export async function getPublicKeyFingerprint(jwkStr) {
  if (!jwkStr) return "NO-KEY";
  try {
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(jwkStr));
    const bytes = Array.from(new Uint8Array(digest)).slice(0, 6);
    return bytes
      .map((b) => b.toString(16).padStart(2, "0").toUpperCase())
      .join("")
      .match(/.{1,4}/g)
      .join(":");
  } catch {
    return "ECDH-P256";
  }
}
