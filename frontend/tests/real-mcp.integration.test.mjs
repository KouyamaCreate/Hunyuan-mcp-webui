import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { createConfiguredServer } from "../server/configured-server.mjs";
import { RealMcpBackend } from "../server/real-mcp-backend.mjs";

const runRealMcp = process.env.HUNYUAN3D_RUN_REAL_MCP === "1";
const realTest = runRealMcp ? test : test.skip;
let server;
let baseUrl;

before(async () => {
  if (!runRealMcp) return;
  server = createConfiguredServer({ backendMode: "real_mcp" });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  baseUrl = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  if (server) await new Promise((resolve) => server.close(resolve));
});

realTest("real MCP stdio bridge exposes v1 contract and health without model execution", async () => {
  const contractResponse = await fetch(`${baseUrl}/api/v1/pipeline_contract_info`);
  assert.equal(contractResponse.status, 200);
  const contract = await contractResponse.json();
  assert.equal(contract.schema_version, "1.0.0");
  assert.ok(contract.schemas.job_request);
  assert.ok(contract.schemas.job_result);
  assert.ok(contract.schemas.asset_manifest);

  const healthResponse = await fetch(`${baseUrl}/api/v1/health`);
  assert.equal(healthResponse.status, 200);
  const health = await healthResponse.json();
  assert.equal(health.backend, "real_mcp");
  assert.equal(health.transport, "stdio");
  assert.equal(health.schema_version, "1.0.0");
});

test("real MCP mode does not silently fall back to mock when the command is unavailable", async () => {
  const backend = new RealMcpBackend({ command: "/private/tmp/hunyuan3d-mcp-command-does-not-exist" });
  await assert.rejects(() => backend.pipelineContractInfo(), /not found|not running|ENOENT|spawn/i);
  await backend.close();
});
