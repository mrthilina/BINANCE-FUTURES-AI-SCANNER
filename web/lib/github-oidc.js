const crypto = require("crypto");

const EXPECTED_AUDIENCE = "https://binance-futures-ai-scanner-mrthilina.vercel.app";
const EXPECTED_REPOSITORY = "mrthilina/BINANCE-FUTURES-AI-SCANNER";
const ALLOWED_WORKFLOWS = new Set([
  "mrthilina/BINANCE-FUTURES-AI-SCANNER/.github/workflows/static.yml@refs/heads/main",
  "mrthilina/BINANCE-FUTURES-AI-SCANNER/.github/workflows/scan.yml@refs/heads/main",
  "mrthilina/BINANCE-FUTURES-AI-SCANNER/.github/workflows/btc-daily.yml@refs/heads/main"
]);

let jwksCache = null;
let jwksCacheAt = 0;

function decodePart(value) {
  return JSON.parse(Buffer.from(value, "base64url").toString("utf8"));
}

async function getSigningKeys() {
  if (jwksCache && Date.now() - jwksCacheAt < 5 * 60 * 1000) return jwksCache;
  const response = await fetch("https://token.actions.githubusercontent.com/.well-known/jwks");
  if (!response.ok) throw new Error("Could not retrieve GitHub Actions signing keys");
  const data = await response.json();
  if (!Array.isArray(data.keys)) throw new Error("GitHub Actions signing-key response is invalid");
  jwksCache = data.keys;
  jwksCacheAt = Date.now();
  return jwksCache;
}

async function verifyGitHubActionsOidc(authorization) {
  try {
    const token = String(authorization || "").replace(/^Bearer\s+/i, "");
    const reject = reason => { console.error("GitHub OIDC rejected:", reason); return false; };
    if (!token || token === authorization) return reject("missing bearer token");
    const parts = token.split(".");
    if (parts.length !== 3) return reject("malformed JWT");
    const header = decodePart(parts[0]);
    const claims = decodePart(parts[1]);
    if (header.alg !== "RS256" || !header.kid) return reject("unsupported JWT header");

    const now = Math.floor(Date.now() / 1000);
    if (claims.iss !== "https://token.actions.githubusercontent.com") return reject("issuer mismatch");
    const audiences = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
    if (!audiences.includes(EXPECTED_AUDIENCE)) return reject("audience mismatch");
    if (!claims.exp || claims.exp < now || (claims.nbf && claims.nbf > now + 60)) return reject("token expired or not yet valid");
    if (claims.repository !== EXPECTED_REPOSITORY || claims.ref !== "refs/heads/main") return reject("repository or ref mismatch");
    if (!ALLOWED_WORKFLOWS.has(claims.workflow_ref)) return reject("workflow_ref mismatch: " + String(claims.workflow_ref || "missing"));

    const keys = await getSigningKeys();
    const jwk = keys.find(key => key.kid === header.kid && key.kty === "RSA");
    if (!jwk) return reject("GitHub signing key id not found");
    const publicKey = crypto.createPublicKey({ key: jwk, format: "jwk" });
    const signed = Buffer.from(parts[0] + "." + parts[1]);
    const signature = Buffer.from(parts[2], "base64url");
    const valid = crypto.verify("RSA-SHA256", signed, publicKey, signature);
    if (!valid) return reject("JWT signature verification failed");
    return true;
  } catch (error) {
    console.error("GitHub Actions OIDC validation failed:", error.message);
    return false;
  }
}

module.exports = { verifyGitHubActionsOidc };
