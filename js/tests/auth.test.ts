import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";
import { resetTokenCache } from "../src/auth.js";
import { resetSandboxConfig } from "../src/config.js";
import { Sandbox } from "../src/sandbox.js";
import { jsonResponse } from "./helpers.js";

type Call = { url: string; auth: string; body: string };

describe("service account keys", () => {
  const originalFetch = globalThis.fetch;
  let calls: Call[];
  let respond: (call: Call) => Response;
  let issued: number;

  const sandbox = { id: "sb-1", name: "n", organizationId: "org-1", projectId: "proj-1", status: "running" };

  // The token endpoint issues a new token each time; the API accepts tokens
  // the test hasn't marked revoked.
  function platform(revoked = new Set<string>()): (call: Call) => Response {
    return (call) => {
      if (call.url.endsWith("/oidc/token")) {
        issued++;
        return jsonResponse({ access_token: `access-${issued}`, token_type: "Bearer", expires_in: 3600 });
      }
      if (revoked.has(call.auth)) return jsonResponse({ message: "unauthenticated" }, 401);
      return jsonResponse(sandbox);
    };
  }

  beforeEach(() => {
    resetSandboxConfig();
    resetTokenCache();
    Sandbox.configure({ apiKey: "lit_sa_test-secret-key", baseUrl: "https://lightning.test" });
    calls = [];
    issued = 0;
    respond = platform();
    globalThis.fetch = (async (input, init) => {
      const call = {
        url: String(input),
        auth: new Headers(init?.headers).get("Authorization") ?? "",
        body: String(init?.body ?? ""),
      };
      calls.push(call);
      return respond(call);
    }) as typeof fetch;
  });

  afterEach(() => {
    resetSandboxConfig();
    resetTokenCache();
    globalThis.fetch = originalFetch;
  });

  it("exchanges the key and sends only the access token to the API", async () => {
    await Sandbox.get({ sandboxId: "sb-1" });
    assert.equal(calls.length, 2);
    assert.equal(calls[0].url, "https://lightning.test/oidc/token");
    assert.deepEqual(Object.fromEntries(new URLSearchParams(calls[0].body)), {
      grant_type: "client_credentials",
      client_secret: "lit_sa_test-secret-key",
    });
    assert.equal(calls[1].auth, "Bearer access-1");
    assert.ok(!calls[1].body.includes("lit_sa_"));
  });

  it("reuses the token, and exchanges once for concurrent requests", async () => {
    await Promise.all([Sandbox.get({ sandboxId: "sb-1" }), Sandbox.get({ sandboxId: "sb-1" })]);
    await Sandbox.get({ sandboxId: "sb-1" });
    assert.equal(issued, 1);
    assert.deepEqual(
      calls.filter((c) => !c.url.endsWith("/oidc/token")).map((c) => c.auth),
      ["Bearer access-1", "Bearer access-1", "Bearer access-1"],
    );
  });

  it("exchanges again and retries once when the API refuses the token", async () => {
    respond = platform(new Set(["Bearer access-1"]));
    await Sandbox.get({ sandboxId: "sb-1" });
    assert.equal(issued, 2);
    assert.equal(calls.at(-1)?.auth, "Bearer access-2");
  });

  it("says why a refused key failed", async () => {
    respond = () => jsonResponse({ error: "invalid_client", error_description: "key expired" }, 401);
    await assert.rejects(Sandbox.get({ sandboxId: "sb-1" }), /refused the service account key: key expired/);
    // The failed exchange isn't cached: the next request tries again.
    respond = platform();
    await Sandbox.get({ sandboxId: "sb-1" });
    assert.equal(issued, 1);
  });

  it("sends any other key as it is", async () => {
    Sandbox.configure({ apiKey: "test-user-token" });
    await Sandbox.get({ sandboxId: "sb-1" });
    assert.equal(calls.length, 1);
    assert.equal(calls[0].auth, "Bearer test-user-token");
  });
});
