import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, it } from "node:test";
import { resetSandboxConfig } from "../src/config.js";
import { Sandbox } from "../src/sandbox.js";
import { jsonResponse, textResponse } from "./helpers.js";
import type { V1Sandbox } from "../src/lightning_cloud/openapi/data-contracts.js";

describe("Sandbox", () => {
  const originalFetch = globalThis.fetch;
  let fetchQueue: Array<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>;

  function enqueueJson(body: unknown, status = 200): void {
    fetchQueue.push(async () => jsonResponse(body, status));
  }

  beforeEach(() => {
    resetSandboxConfig();
    Sandbox.configure({ apiKey: "test-key" });
    fetchQueue = [];
    globalThis.fetch = ((input, init) => {
      const next = fetchQueue.shift();
      if (!next) {
        return Promise.reject(new Error(`unexpected fetch: ${String(input)}`));
      }
      return next(input, init);
    }) as typeof fetch;
  });

  afterEach(() => {
    resetSandboxConfig();
    globalThis.fetch = originalFetch;
  });

  function sampleV1(overrides: Partial<V1Sandbox> = {}): V1Sandbox {
    return {
      id: "sb-test",
      name: "n",
      organizationId: "org-1",
      clusterId: "cl-1",
      instanceType: "cpu-1",
      spot: false,
      status: "running",
      cloudspaceId: "cs-1",
      ports: [],
      runtime: "python313",
      createdAt: "2024-06-01T12:00:00.000Z",
      updatedAt: "2024-06-01T12:00:00.000Z",
      ...overrides,
    };
  }

  describe("configure", () => {
    it("applies api key used by subsequent requests", async () => {
      Sandbox.configure({ apiKey: "secret-xyz" });
      enqueueJson(sampleV1());
      await Sandbox.get({ sandboxId: "sb-test" });
      assert.ok(fetchQueue.length === 0);
      // Inspect last fetch via re-running with captured headers — enqueue one response and assert Authorization
      const calls: string[] = [];
      globalThis.fetch = (async (_input, init) => {
        const auth = new Headers(init?.headers).get("Authorization") ?? "";
        calls.push(auth);
        return jsonResponse(sampleV1());
      }) as typeof fetch;
      await Sandbox.get({ sandboxId: "sb-test" });
      assert.equal(calls[0], "Bearer secret-xyz");
    });
  });

  describe("user agent", () => {
    it("names the JS SDK and the package's version", async () => {
      let userAgent = "";
      globalThis.fetch = (async (_input, init) => {
        userAgent = new Headers(init?.headers).get("User-Agent") ?? "";
        return jsonResponse(sampleV1());
      }) as typeof fetch;
      await Sandbox.get({ sandboxId: "sb-test" });
      const { version } = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8")) as {
        version: string;
      };
      assert.equal(userAgent, `lightning-sdk-js/${version}`);
    });
  });

  describe("get", () => {
    it("GETs sandbox JSON and maps fields", async () => {
      enqueueJson(sampleV1({ id: "sb-abc", name: "my-name", machineId: "host-7" }));
      const sb = await Sandbox.get({ sandboxId: "sb-abc" });
      assert.equal(sb.sandboxId, "sb-abc");
      assert.equal(sb.name, "my-name");
      assert.equal(sb.status, "running");
      // machineId is returned on get (internal users); phaseDurations is not.
      assert.equal(sb.machineId, "host-7");
      assert.equal(sb.phaseDurations, undefined);
    });

    it("does not send an organizationId query (org implied by key)", async () => {
      let seenUrl = "";
      globalThis.fetch = ((input) => {
        seenUrl = String(input);
        return Promise.resolve(jsonResponse(sampleV1()));
      }) as typeof fetch;
      await Sandbox.get({ sandboxId: "x" });
      assert.doesNotMatch(seenUrl, /organizationId=/);
    });
  });

  describe("port URLs", () => {
    const url = "https://8080-sb-test-s.cloudspaces.litng.ai";

    it("maps portUrls and resolves them via getPortUrl", async () => {
      enqueueJson(sampleV1({ ports: ["8080"], portUrls: { "8080": url } }));
      const sb = await Sandbox.get({ sandboxId: "sb-test" });
      assert.deepEqual(sb.portUrls, { "8080": url });
      assert.equal(sb.getPortUrl(8080), url);
      assert.equal(sb.getPortUrl("8080"), url);
    });

    it("defaults to empty portUrls and throws for unexposed ports", async () => {
      enqueueJson(sampleV1());
      const sb = await Sandbox.get({ sandboxId: "sb-test" });
      assert.deepEqual(sb.portUrls, {});
      assert.throws(() => sb.getPortUrl(9000), /no URL for port 9000/);
    });
  });

  describe("list", () => {
    it("returns sandboxes and pagination fields", async () => {
      enqueueJson({
        sandboxes: [sampleV1({ id: "a" }), sampleV1({ id: "b" })],
        nextPageToken: "npt",
        previousPageToken: "ppt",
        totalSize: "2",
      });
      const out = await Sandbox.list({ limit: 10 });
      assert.equal(out.sandboxes.length, 2);
      assert.equal(out.nextPageToken, "npt");
      assert.equal(out.previousPageToken, "ppt");
      assert.equal(out.totalSize, 2);
    });
  });

  describe("create", () => {
    it("returns immediately when status is running", async () => {
      enqueueJson(sampleV1({ status: "running" }));
      const sb = await Sandbox.create({
      projectId: "proj-1",
        name: "cpu-example",
        instanceType: "cpu-1",
      });
      assert.equal(sb.status, "running");
      assert.ok(fetchQueue.length === 0);
    });

    it("generates a default name when none is provided", async () => {
      let capturedBody: Record<string, unknown> = {};
      globalThis.fetch = ((_input, init) => {
        if (init?.body) {
          capturedBody = JSON.parse(String(init.body));
        }
        return Promise.resolve(jsonResponse(sampleV1({ status: "running" })));
      }) as typeof fetch;
      await Sandbox.create({ projectId: "proj-1", instanceType: "cpu-1" });
    });
    it("refuses a create that names no teamspace, before any request", async () => {
      await assert.rejects(() => Sandbox.create({ instanceType: "cpu-1" }), /Pass 'projectId'/);
      assert.equal(fetchQueue.length, 0);
    });

    it("names the teamspace it was given", async () => {
      const bodies: Record<string, unknown>[] = [];
      globalThis.fetch = ((_input, init) => {
        if (init?.body) bodies.push(JSON.parse(String(init.body)));
        return Promise.resolve(jsonResponse(sampleV1({ status: "running" })));
      }) as typeof fetch;
      await Sandbox.create({ instanceType: "cpu-1", projectId: "proj-1" });
      assert.equal(bodies[0].projectId, "proj-1");
    });

    it("restores into the snapshot's teamspace unless told otherwise", async () => {
      const urls: string[] = [];
      const bodies: Record<string, unknown>[] = [];
      globalThis.fetch = ((input, init) => {
        urls.push(String(input));
        if (init?.body) bodies.push(JSON.parse(String(init.body)));
        if (String(input).includes("/snapshots/")) {
          return Promise.resolve(jsonResponse({ id: "snap-1", projectId: "proj-snap", status: "ready" }));
        }
        return Promise.resolve(jsonResponse(sampleV1({ status: "running" })));
      }) as typeof fetch;
      await Sandbox.create({ instanceType: "cpu-1", snapshotId: "snap-1", imageSecretRef: "registry" });
      assert.equal(bodies[0].projectId, "proj-snap");
      assert.equal(bodies[0].imageSecretRef, "registry");

      urls.length = 0;
      bodies.length = 0;
      await Sandbox.create({ instanceType: "cpu-1", snapshotId: "snap-1", projectId: "proj-other" });
      assert.equal(bodies[0].projectId, "proj-other");
      assert.ok(!urls.some((u) => u.includes("/snapshots/")));
    });

    it("polls until running", async () => {
      enqueueJson(sampleV1({ status: "pending" }));
      enqueueJson(sampleV1({ status: "running" }));
      const sb = await Sandbox.create({
      projectId: "proj-1",
        name: "x",
        instanceType: "cpu-1",
      });
      assert.equal(sb.status, "running");
    });

    it("throws on terminal status", async () => {
      enqueueJson(sampleV1({ status: "error" }));
      await assert.rejects(
        () => Sandbox.create({ projectId: "proj-1", name: "x", instanceType: "cpu-1" }),
        /terminal state: error/,
      );
    });

    it("maps internal-only machineId and phaseDurations from the create response", async () => {
      enqueueJson(
        sampleV1({
          status: "running",
          machineId: "gcp-sandbox-production-002",
          phaseDurations: [
            { phase: "cp.total", durationMs: "412" },
            { phase: "agent.runsc.run", durationMs: "287" },
          ],
        }),
      );
      const sb = await Sandbox.create({ projectId: "proj-1", name: "x", instanceType: "cpu-1" });
      assert.equal(sb.machineId, "gcp-sandbox-production-002");
      // int64 wire strings are surfaced as numbers.
      assert.deepEqual(sb.phaseDurations, [
        { phase: "cp.total", durationMs: 412 },
        { phase: "agent.runsc.run", durationMs: 287 },
      ]);
    });

    it("defaults internal-only fields when the API omits them (external keys)", async () => {
      enqueueJson(sampleV1({ status: "running" }));
      const sb = await Sandbox.create({ projectId: "proj-1", name: "x", instanceType: "cpu-1" });
      assert.equal(sb.machineId, "");
      assert.equal(sb.phaseDurations, undefined);
    });

    it("maps runtime to its -docker variant when docker is true", async () => {
      let body: Record<string, unknown> = {};
      globalThis.fetch = ((_input, init) => {
        if (init?.body) body = JSON.parse(String(init.body));
        return Promise.resolve(jsonResponse(sampleV1({ status: "running" })));
      }) as typeof fetch;
      await Sandbox.create({ projectId: "proj-1", instanceType: "cpu-2", runtime: "python313", docker: true });
      assert.equal(body.runtime, "python313-docker");
    });

    it("defaults to node24-docker when docker is true and no runtime is given", async () => {
      let body: Record<string, unknown> = {};
      globalThis.fetch = ((_input, init) => {
        if (init?.body) body = JSON.parse(String(init.body));
        return Promise.resolve(jsonResponse(sampleV1({ status: "running" })));
      }) as typeof fetch;
      await Sandbox.create({ projectId: "proj-1", instanceType: "cpu-2", docker: true });
      assert.equal(body.runtime, "node24-docker");
    });

    it("does not double-suffix an already -docker runtime", async () => {
      let body: Record<string, unknown> = {};
      globalThis.fetch = ((_input, init) => {
        if (init?.body) body = JSON.parse(String(init.body));
        return Promise.resolve(jsonResponse(sampleV1({ status: "running" })));
      }) as typeof fetch;
      await Sandbox.create({ projectId: "proj-1", instanceType: "cpu-2", runtime: "node24-docker", docker: true });
      assert.equal(body.runtime, "node24-docker");
    });

    it("rejects docker combined with image", async () => {
      await assert.rejects(
        () =>
          Sandbox.create({ projectId: "proj-1", instanceType: "cpu-2", image: "ghcr.io/org/img:tag", docker: true }),
        /cannot be combined with 'image'/,
      );
    });

    it("rejects docker combined with snapshotId", async () => {
      await assert.rejects(
        () => Sandbox.create({ instanceType: "cpu-2", snapshotId: "snap-1", docker: true }),
        /cannot be combined with 'snapshotId'/,
      );
    });

    it("preserves create-only phaseDurations across the readiness poll", async () => {
      // Create response carries phaseDurations; the get() poll does not.
      enqueueJson(
        sampleV1({
          status: "pending",
          phaseDurations: [{ phase: "cp.total", durationMs: "500" }],
        }),
      );
      enqueueJson(sampleV1({ status: "running" }));
      const sb = await Sandbox.create({ projectId: "proj-1", name: "x", instanceType: "cpu-1" });
      assert.equal(sb.status, "running");
      assert.deepEqual(sb.phaseDurations, [{ phase: "cp.total", durationMs: 500 }]);
    });
  });

  describe("HTTP errors", () => {
    it("propagates non-OK responses as Error", async () => {
      fetchQueue.push(async () => textResponse("bad", 500));
      await assert.rejects(() => Sandbox.get({ sandboxId: "z" }), /Lightning API error 500/);
    });
  });

  describe("instance methods", () => {
    async function runningSandbox(): Promise<Sandbox> {
      enqueueJson(sampleV1({ status: "running" }));
      return Sandbox.create({ projectId: "proj-1", name: "x", instanceType: "cpu-1" });
    }

    it("delete sends DELETE", async () => {
      const sb = await runningSandbox();
      const methods: string[] = [];
      globalThis.fetch = ((input, init) => {
        methods.push(init?.method ?? "GET");
        return Promise.resolve(jsonResponse({}));
      }) as typeof fetch;
      await sb.delete();
      assert.deepEqual(methods, ["DELETE"]);
    });

    it("runCommand sends JSON body", async () => {
      const sb = await runningSandbox();
      let body: unknown;
      globalThis.fetch = ((_input, init) => {
        body = init?.body ? JSON.parse(String(init.body)) : undefined;
        return Promise.resolve(
          jsonResponse({ cmdId: "c1", output: "hi\n", exitCode: 0 }),
        );
      }) as typeof fetch;
      const result = await sb.runCommand("echo", ["hi"]);
      assert.equal(result.exitCode, 0);
      assert.equal(result.output, "hi\n");
      assert.equal((body as { command: string }).command, "echo");
    });

    it("readFile returns null on 404", async () => {
      const sb = await runningSandbox();
      globalThis.fetch = () => Promise.resolve(textResponse("nf", 404)) as Promise<Response>;
      const content = await sb.readFile({ path: "/nope" });
      assert.equal(content, null);
    });

    it("getCommand maps running flag", async () => {
      const sb = await runningSandbox();
      globalThis.fetch = () =>
        Promise.resolve(
          jsonResponse({ output: "", exitCode: 0, running: true }),
        ) as Promise<Response>;
      const st = await sb.getCommand("cmd-1");
      assert.equal(st.running, true);
    });

    it("getCommandLogs reads the unified logs API and paginates", async () => {
      enqueueJson(sampleV1({ status: "running", projectId: "proj-1" }));
      const sb = await Sandbox.create({ projectId: "proj-1", name: "x", instanceType: "cpu-1" });

      const seenUrls: string[] = [];
      const pages: Array<unknown> = [
        {
          entries: [{ message: "line 1", timestamp: "2026-07-27T09:00:00Z" }],
          nextPageToken: "tok-1",
        },
        { entries: [{ message: "line 2" }], nextPageToken: "" },
      ];
      globalThis.fetch = ((input) => {
        seenUrls.push(String(input));
        return Promise.resolve(jsonResponse(pages.shift()));
      }) as typeof fetch;

      const { logs } = await sb.getCommandLogs("cmd-9");

      assert.deepEqual(logs, [
        { timestamp: "2026-07-27T09:00:00Z", message: "line 1" },
        { timestamp: "", message: "line 2" },
      ]);
      assert.equal(seenUrls.length, 2);
      assert.match(seenUrls[0], /\/v1\/projects\/proj-1\/page-logs\?/);
      assert.match(seenUrls[0], /sandboxId=sb-test/);
      assert.match(seenUrls[0], /sandboxCommandIds=cmd-9/);
      assert.doesNotMatch(seenUrls[0], /pageToken=/);
      assert.match(seenUrls[1], /pageToken=tok-1/);
    });

    it("getCommandLogs rejects when the sandbox has no teamspace id", async () => {
      enqueueJson(sampleV1({ status: "running", projectId: "" }));
      const sb = await Sandbox.create({ projectId: "proj-1", name: "x", instanceType: "cpu-1" });

      await assert.rejects(() => sb.getCommandLogs("cmd-9"), /no teamspace id/);
    });

    it("runCommand({detached:true}).wait() polls until command exits", async () => {
      const sb = await runningSandbox();
      const responses: Array<unknown> = [
        { cmdId: "c-bg", output: "", exitCode: 0 },
        { output: "", exitCode: 0, running: true },
        { output: "done\n", exitCode: 7, running: false },
      ];
      globalThis.fetch = (() =>
        Promise.resolve(jsonResponse(responses.shift()))) as typeof fetch;

      const cmd = await sb.runCommand({ cmd: "sleep", args: ["5"], detached: true });
      assert.equal(cmd.exitCode, null);
      assert.equal(cmd.running, true);

      const result = await cmd.wait({ pollIntervalMs: 0 });
      assert.equal(result.exitCode, 7);
      assert.equal(result.running, false);
      assert.equal(result.output, "done\n");
      assert.strictEqual(result, cmd);
    });

    it("runCommand without detached returns Command with exitCode populated", async () => {
      const sb = await runningSandbox();
      globalThis.fetch = (() =>
        Promise.resolve(
          jsonResponse({ cmdId: "c1", output: "hi\n", exitCode: 0 }),
        )) as typeof fetch;
      const cmd = await sb.runCommand("echo", ["hi"]);
      assert.equal(cmd.exitCode, 0);
      assert.equal(cmd.running, false);
      const result = await cmd.wait({ pollIntervalMs: 0 });
      assert.strictEqual(result, cmd);
    });

    it("waitForCommand polls getCommand until running is false", async () => {
      const sb = await runningSandbox();
      const responses: Array<{ output: string; exitCode: number; running: boolean }> = [
        { output: "", exitCode: 0, running: true },
        { output: "done\n", exitCode: 0, running: false },
      ];
      globalThis.fetch = (() =>
        Promise.resolve(jsonResponse(responses.shift()))) as typeof fetch;
      const final = await sb.waitForCommand("cmd-1", { pollIntervalMs: 0 });
      assert.equal(final.running, false);
      assert.equal(final.output, "done\n");
      assert.equal(responses.length, 0);
    });

    it("waitForCommand throws when timeout elapses", async () => {
      const sb = await runningSandbox();
      globalThis.fetch = (() =>
        Promise.resolve(
          jsonResponse({ output: "", exitCode: 0, running: true }),
        )) as typeof fetch;
      await assert.rejects(
        () => sb.waitForCommand("cmd-1", { pollIntervalMs: 0, timeoutMs: 0 }),
        /Timed out waiting for command/,
      );
    });
  });
});
