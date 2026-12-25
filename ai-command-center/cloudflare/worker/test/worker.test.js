import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

const env = {
  COMMAND_CENTER_API_TOKEN: "a".repeat(64),
  OPENAI_API_KEY: "test-openai-key",
  OPENAI_MODEL: "test-model"
};

function request(path, { method = "GET", headers = {}, body } = {}) {
  return new Request(`https://example.test${path}`, { method, headers, body });
}

test("health endpoint is public and does not call provider", async () => {
  const response = await worker.fetch(request("/health"), env);
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { status: "ok" });
});

test("unknown paths and unsupported methods are rejected", async () => {
  assert.equal((await worker.fetch(request("/unknown"), env)).status, 404);
  assert.equal((await worker.fetch(request("/health", { method: "POST" }), env)).status, 405);
});

test("message endpoint rejects invalid authorization before reading payload", async () => {
  const response = await worker.fetch(request("/v1/director/message", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ message: "bonjour" })
  }), env);
  assert.equal(response.status, 401);
});

test("message endpoint validates content type and payload", async () => {
  const headers = { authorization: `Bearer ${env.COMMAND_CENTER_API_TOKEN}` };
  const wrongType = await worker.fetch(request("/v1/director/message", {
    method: "POST", headers, body: "x"
  }), env);
  assert.equal(wrongType.status, 415);
  const extraField = await worker.fetch(request("/v1/director/message", {
    method: "POST",
    headers: { ...headers, "content-type": "application/json" },
    body: JSON.stringify({ message: "bonjour", agent: "finance" })
  }), env);
  assert.equal(extraField.status, 400);
});

test("message endpoint rejects malformed and oversized declared lengths", async () => {
  const headers = {
    authorization: `Bearer ${env.COMMAND_CENTER_API_TOKEN}`,
    "content-type": "application/json"
  };
  const malformed = await worker.fetch(request("/v1/director/message", {
    method: "POST",
    headers: { ...headers, "content-length": "not-a-number" },
    body: JSON.stringify({ message: "bonjour" })
  }), env);
  assert.equal(malformed.status, 400);

  const oversized = await worker.fetch(request("/v1/director/message", {
    method: "POST",
    headers: { ...headers, "content-length": "32001" },
    body: JSON.stringify({ message: "bonjour" })
  }), env);
  assert.equal(oversized.status, 413);
});

test("message endpoint fails closed when provider configuration is missing", async () => {
  const response = await worker.fetch(request("/v1/director/message", {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.COMMAND_CENTER_API_TOKEN}`,
      "content-type": "application/json"
    },
    body: JSON.stringify({ message: "Bonjour" })
  }), { ...env, OPENAI_API_KEY: "" });
  assert.equal(response.status, 503);
  assert.deepEqual(await response.json(), { error: "service_not_configured" });
});

test("valid request returns a draft and never exposes provider errors", async (t) => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    assert.equal(url, "https://api.openai.com/v1/responses");
    assert.equal(options.headers.authorization, `Bearer ${env.OPENAI_API_KEY}`);
    const body = JSON.parse(options.body);
    assert.equal(body.model, env.OPENAI_MODEL);
    return Response.json({
      output: [{ type: "message", content: [{ type: "output_text", text: "Bonjour, voici le plan." }] }]
    });
  };
  t.after(() => { globalThis.fetch = originalFetch; });

  const response = await worker.fetch(request("/v1/director/message", {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.COMMAND_CENTER_API_TOKEN}`,
      "content-type": "application/json"
    },
    body: JSON.stringify({ message: "Aide-moi à planifier." })
  }), env);
  assert.equal(response.status, 200);
  const data = await response.json();
  assert.equal(data.agent, "director");
  assert.equal(data.response, "Bonjour, voici le plan.");
  assert.equal(data.execution, "draft_only_no_external_actions");
});

test("provider failure returns a sanitized error", async (t) => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => { throw new Error("secret-bearing internal error"); };
  t.after(() => { globalThis.fetch = originalFetch; });

  const response = await worker.fetch(request("/v1/director/message", {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.COMMAND_CENTER_API_TOKEN}`,
      "content-type": "application/json"
    },
    body: JSON.stringify({ message: "Bonjour" })
  }), env);
  assert.equal(response.status, 502);
  const data = await response.json();
  assert.equal(JSON.stringify(data).includes("secret-bearing"), false);
});


test("message endpoint rejects invalid JSON, invalid UTF-8 and oversized actual bodies", async () => {
  const headers = {
    authorization: "Bearer " + env.COMMAND_CENTER_API_TOKEN,
    "content-type": "application/json"
  };
  const invalidJson = await worker.fetch(request("/v1/director/message", {
    method: "POST", headers, body: "{invalid"
  }), env);
  assert.equal(invalidJson.status, 400);

  const invalidUtf8 = new Request("https://example.test/v1/director/message", {
    method: "POST", headers, body: new Uint8Array([0xc3, 0x28])
  });
  assert.equal((await worker.fetch(invalidUtf8, env)).status, 400);

  const oversized = await worker.fetch(request("/v1/director/message", {
    method: "POST", headers, body: "x".repeat(32_001)
  }), env);
  assert.equal(oversized.status, 413);
});

test("message endpoint rejects a message over the character limit", async () => {
  const response = await worker.fetch(request("/v1/director/message", {
    method: "POST",
    headers: {
      authorization: "Bearer " + env.COMMAND_CENTER_API_TOKEN,
      "content-type": "application/json"
    },
    body: JSON.stringify({ message: "x".repeat(12_001) })
  }), env);
  assert.equal(response.status, 400);
});

test("upstream HTTP errors are sanitized", async (t) => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response("private provider details", { status: 429 });
  t.after(() => { globalThis.fetch = originalFetch; });

  const response = await worker.fetch(request("/v1/director/message", {
    method: "POST",
    headers: {
      authorization: "Bearer " + env.COMMAND_CENTER_API_TOKEN,
      "content-type": "application/json"
    },
    body: JSON.stringify({ message: "Bonjour" })
  }), env);
  assert.equal(response.status, 502);
  assert.equal((await response.text()).includes("private provider details"), false);
});
