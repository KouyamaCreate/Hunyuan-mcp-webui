import http from "node:http";
import { error, json, readBody, serveStatic } from "./mock-mcp-core.mjs";
import { RealMcpBackend } from "./real-mcp-backend.mjs";

export function createRealMcpServer({ backend = new RealMcpBackend(), logger = () => {} } = {}) {
  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://${req.headers.host || "127.0.0.1"}`);
    res.setHeader("Access-Control-Allow-Origin", "*");
    res.setHeader("Access-Control-Allow-Headers", "Content-Type");
    res.setHeader("Access-Control-Allow-Methods", "GET,POST,OPTIONS");
    if (req.method === "OPTIONS") return json(res, 204, {});
    if (req.method === "GET" && (await serveStatic(res, url.pathname))) return;
    if (!url.pathname.startsWith("/api/v1")) return error(res, 404, "Not found", "not_found");

    try {
      if (req.method === "GET" && url.pathname === "/api/v1/health") {
        return json(res, 200, await backend.health());
      }
      if (req.method === "GET" && url.pathname === "/api/v1/pipeline_contract_info") {
        return json(res, 200, await backend.pipelineContractInfo());
      }
      if (req.method === "POST" && url.pathname === "/api/v1/validate_pipeline_contract") {
        const body = await readBody(req);
        return json(res, 200, await backend.validatePipelineContract(body));
      }
      if (req.method === "GET" && url.pathname === "/api/v1/worker_registry") {
        return json(res, 200, await backend.workerRegistry());
      }
      if (req.method === "GET" && url.pathname === "/api/v1/worker_health") {
        const worker = url.searchParams.get("worker") || "shape";
        const timeoutSeconds = Number(url.searchParams.get("timeout_seconds") || 30);
        return json(res, 200, await backend.workerHealth(worker, timeoutSeconds));
      }
      if (req.method === "POST" && url.pathname === "/api/v1/execute_worker_job") {
        const body = await readBody(req);
        if (!body.worker || !body.request_path) return error(res, 400, "worker and request_path are required", "execute_input_required");
        const result = await backend.executeWorkerJob(body.worker, body.request_path, Number(body.timeout_seconds || 14400));
        return json(res, 200, result);
      }
      if (url.pathname === "/api/v1/jobs") {
        return error(res, 501, "The real MCP adapter exposes execute_worker_job; UI pipeline orchestration is not enabled in real_mcp mode yet", "real_pipeline_not_implemented");
      }
      if (url.pathname.startsWith("/api/v1/jobs/")) {
        return error(res, 501, "Job polling is not enabled in real_mcp mode yet", "real_pipeline_not_implemented");
      }
      return error(res, 404, "Not found", "not_found");
    } catch (requestError) {
      logger(`real MCP request failed: ${requestError.message}`);
      return error(res, 503, requestError.message, "real_mcp_unavailable");
    }
  });
  server.on("close", () => { void backend.close(); });
  server.backend = backend;
  return server;
}
