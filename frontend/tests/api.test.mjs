import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { createMockMcpServer } from "../server/mock-mcp-core.mjs";

let server;
let baseUrl;

before(async () => {
  server = createMockMcpServer();
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  baseUrl = `http://127.0.0.1:${address.port}`;
});

after(async () => {
  await new Promise((resolve) => server.close(resolve));
});

async function api(path, options) {
  const response = await fetch(`${baseUrl}/api/v1${path}`, options);
  const contentType = response.headers.get("content-type") ?? "";
  const body = contentType.includes("application/json") ? await response.json() : await response.text();
  return { response, body };
}

async function waitForStatus(jobId, expectedStatus = "completed") {
  const deadline = Date.now() + 6000;
  while (Date.now() < deadline) {
    const { body } = await api(`/jobs/${jobId}`);
    if (body.job.status === expectedStatus) return body.job;
    await new Promise((resolve) => setTimeout(resolve, 120));
  }
  throw new Error(`Timed out waiting for ${expectedStatus}`);
}

test("health and multiview job contract expose progress and artifacts", async () => {
  const health = await api("/health");
  assert.equal(health.response.status, 200);
  assert.equal(health.body.backend, "mock-mcp");
  assert.equal(health.body.schema_version, "1.0.0");

  const contract = await api("/pipeline_contract_info");
  assert.equal(contract.response.status, 200);
  assert.equal(contract.body.schema_version, "1.0.0");
  assert.match(contract.body.schemas.job_result, /job-result:1\.0\.0$/);

  const created = await api("/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      schema_version: "1.0.0",
      job_id: "ui-contract-001",
      worker: "image",
      operation: "generate_reference_multiview",
      input: { prompt: "small red robot", views: ["front", "left", "back", "right"] },
      options: { profile: "balanced" },
      output: { format: "glb" },
      metadata: { source: "api-test" }
    })
  });
  assert.equal(created.response.status, 202);
  assert.equal(created.body.job.status, "running");
  assert.equal(created.body.job.job_request.schema_version, "1.0.0");
  assert.equal(created.body.job.job_result.status, "running");
  assert.equal(created.body.job.stages.length, 3);

  const completed = await waitForStatus(created.body.job.id);
  assert.equal(completed.progress, 100);
  assert.equal(completed.job_result.status, "succeeded");
  assert.equal(completed.asset_manifest.schema_version, "1.0.0");
  assert.equal(completed.artifacts.length, 5);
  assert.deepEqual(completed.artifacts.filter((artifact) => artifact.kind === "image").map((artifact) => artifact.direction), ["front", "left", "back", "right"]);
  assert.equal(completed.job_result.artifacts.length, 5);
  assert.deepEqual(completed.job_result.artifacts.filter((artifact) => artifact.kind === "image").map((artifact) => artifact.view), ["front", "left", "back", "right"]);

  for (const [schema_name, document] of Object.entries({ job_request: completed.job_request, job_result: completed.job_result, asset_manifest: completed.asset_manifest })) {
    const validation = await api("/validate_pipeline_contract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ schema_name, payload_json: JSON.stringify(document) })
    });
    assert.equal(validation.response.status, 200);
    assert.equal(validation.body.valid, true);
    assert.equal(validation.body.schema_version, "1.0.0");
  }

  const image = await api(`/jobs/${completed.id}/artifacts/reference-front`);
  assert.equal(image.response.status, 200);
  assert.match(image.response.headers.get("content-disposition"), /attachment/);
  assert.match(image.body, /MOCK REFERENCE/);

  const glb = await api(`/jobs/${completed.id}/artifacts/model-glb`);
  assert.equal(glb.response.status, 200);
  assert.match(glb.response.headers.get("content-disposition"), /\.glb/);
  assert.match(glb.body, /MOCK_GLTF_BINARY/);
});

test("image input validation, cancellation and retry are available", async () => {
  const invalid = await api("/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode: "image_to_3d", prompt: "robot" })
  });
  assert.equal(invalid.response.status, 400);
  assert.equal(invalid.body.error.code, "image_required");

  const created = await api("/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode: "image_to_3d", inputImage: { name: "reference.png", type: "image/png", size: 128 } })
  });
  const cancelled = await api(`/jobs/${created.body.job.id}/cancel`, { method: "POST", body: "{}" });
  assert.equal(cancelled.response.status, 200);
  assert.equal(cancelled.body.job.status, "cancelled");

  const retried = await api(`/jobs/${created.body.job.id}/retry`, { method: "POST", body: "{}" });
  assert.equal(retried.response.status, 202);
  assert.equal(retried.body.job.attempt, 2);
  const completed = await waitForStatus(created.body.job.id);
  assert.equal(completed.status, "completed");
  assert.equal(completed.job_result.status, "succeeded");
});
