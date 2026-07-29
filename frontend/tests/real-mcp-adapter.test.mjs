import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { createRealMcpServer } from "../server/real-mcp-server.mjs";

const calls = [];
const fakeBackend = {
  async health() { calls.push(["health"]); return { status: "ok", backend: "real_mcp", schema_version: "1.0.0" }; },
  async pipelineContractInfo() { calls.push(["pipeline_contract_info"]); return { schema_version: "1.0.0", schemas: {} }; },
  async validatePipelineContract(input) { calls.push(["validate_pipeline_contract", input]); return { schema_name: input.schema_name, schema_version: "1.0.0", valid: true, errors: [] }; },
  async workerRegistry() { calls.push(["worker_registry"]); return { workers: { shape: { exists: true } } }; },
  async workerHealth(worker, timeoutSeconds) { calls.push(["worker_health", worker, timeoutSeconds]); return { worker, status: "healthy" }; },
  async executeWorkerJob(worker, requestPath, timeoutSeconds) { calls.push(["execute_worker_job", worker, requestPath, timeoutSeconds]); return { worker, result: { status: "succeeded" } }; },
  async close() {}
};

let server;
let baseUrl;

before(async () => {
  server = createRealMcpServer({ backend: fakeBackend });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  baseUrl = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  await new Promise((resolve) => server.close(resolve));
});

test("real_mcp HTTP adapter bridges discovery, validation, health and execution without mock fallback", async () => {
  const registry = await fetch(`${baseUrl}/api/v1/worker_registry`);
  assert.deepEqual((await registry.json()).workers.shape, { exists: true });

  const health = await fetch(`${baseUrl}/api/v1/worker_health?worker=shape&timeout_seconds=7`);
  assert.equal((await health.json()).status, "healthy");

  const validation = await fetch(`${baseUrl}/api/v1/validate_pipeline_contract`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ schema_name: "job_result", payload_json: "{}" })
  });
  assert.equal((await validation.json()).valid, true);

  const execution = await fetch(`${baseUrl}/api/v1/execute_worker_job`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ worker: "shape", request_path: "requests/job.json", timeout_seconds: 8 })
  });
  assert.equal((await execution.json()).result.status, "succeeded");

  const jobs = await fetch(`${baseUrl}/api/v1/jobs`, { method: "POST", body: "{}" });
  assert.equal(jobs.status, 501);
  const jobsError = await jobs.json();
  assert.equal(jobsError.error.code, "real_pipeline_not_implemented");
  assert.ok(calls.some(([name]) => name === "worker_registry"));
  assert.ok(calls.some(([name]) => name === "worker_health"));
  assert.ok(calls.some(([name]) => name === "execute_worker_job"));
});
