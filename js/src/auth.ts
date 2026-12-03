import { USER_AGENT } from "./user-agent.js";

/** Service-account keys start with this. Any other key is sent as it is. */
export const SERVICE_ACCOUNT_KEY_PREFIX = "lit_sa_";

// Exchange again with this long left, so no request leaves with a token that
// expires on the way.
const REFRESH_MARGIN_MS = 5 * 60 * 1000;

type ExchangedToken = { accessToken: string; expiresAt: number };

// One pending or finished exchange per origin and key, shared by concurrent
// requests so a burst of them exchanges once.
const exchanges = new Map<string, Promise<ExchangedToken>>();

export function isServiceAccountKey(key: string): boolean {
  return key.startsWith(SERVICE_ACCOUNT_KEY_PREFIX);
}

/**
 * The bearer token a request sends for `key`. A service-account key is
 * exchanged at `/oidc/token` for a short-lived access token, which is reused
 * until it nears expiry; the key itself is only ever sent to that endpoint.
 *
 * `rejected` is a token the API refused, which forces a new exchange unless
 * another request has already replaced it.
 */
export async function bearerToken(key: string, baseUrl: string, rejected?: string): Promise<string> {
  if (!isServiceAccountKey(key)) return key;
  const id = `${baseUrl}\0${key}`;
  const held = exchanges.get(id);
  if (held) {
    const token = await held.catch(() => undefined);
    if (token && usable(token, rejected)) return token.accessToken;
    // Another request already started a new exchange while this one waited.
    if (exchanges.get(id) !== held) return bearerToken(key, baseUrl, rejected);
  }
  const exchange = exchangeKey(key, baseUrl);
  exchanges.set(id, exchange);
  try {
    return (await exchange).accessToken;
  } catch (err) {
    if (exchanges.get(id) === exchange) exchanges.delete(id);
    throw err;
  }
}

/** Forgets every exchanged token (for tests and process isolation). */
export function resetTokenCache(): void {
  exchanges.clear();
}

function usable(token: ExchangedToken, rejected?: string): boolean {
  if (rejected !== undefined) return token.accessToken !== rejected;
  return token.expiresAt - Date.now() >= REFRESH_MARGIN_MS;
}

async function exchangeKey(key: string, baseUrl: string): Promise<ExchangedToken> {
  const origin = baseUrl.replace(/\/+$/, "");
  let resp: Response;
  try {
    resp = await fetch(`${origin}/oidc/token`, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": USER_AGENT,
      },
      // No client_id: the key alone names its service account.
      body: new URLSearchParams({ grant_type: "client_credentials", client_secret: key }).toString(),
    });
  } catch (err) {
    throw new Error(`Couldn't reach ${origin} to exchange the service account key. Check your connection and try again.`, {
      cause: err,
    });
  }
  const body = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
  if (resp.ok) {
    const { access_token: accessToken, expires_in: expiresIn } = body;
    if (typeof accessToken === "string" && accessToken && typeof expiresIn === "number" && expiresIn > 0) {
      return { accessToken, expiresAt: Date.now() + expiresIn * 1000 };
    }
    throw new Error("Lightning answered the service account key exchange without a usable token.");
  }
  if (resp.status === 401 && body.error === "invalid_client") {
    const reason = typeof body.error_description === "string" && body.error_description
      ? body.error_description
      : "invalid service account key";
    throw new Error(`Lightning refused the service account key: ${reason}. Create a new key for the service account.`);
  }
  if (resp.status === 400 && body.error === "unsupported_grant_type") {
    throw new Error(`${origin} doesn't accept service account keys.`);
  }
  const error = typeof body.error === "string" ? ` ${body.error}` : "";
  throw new Error(`Lightning answered the service account key exchange with ${resp.status}${error}.`);
}
