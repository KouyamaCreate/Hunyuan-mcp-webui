import { McpStdioClient } from "./mcp-stdio-client.mjs";

const DEFAULT_MCP_COMMAND = "/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui/run_mcp_server.sh";
const DEFAULT_MCP_ROOT = "/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui";

export class RealMcpBackend {
  constructor({
    command = process.env.HUNYUAN3D_MCP_COMMAND || DEFAULT_MCP_COMMAND,
    cwd = process.env.HUNYUAN3D_MCP_ROOT || DEFAULT_MCP_ROOT,
    client = null
  } = {}) {
    this.command = command;
    this.cwd = cwd;
    this.client = client ?? new McpStdioClient({
      command,
      cwd,
      timeoutMs: Number(process.env.HUNYUAN3D_MCP_TIMEOUT_MS || 30000)
    });
  }

  async pipelineContractInfo() {
    return this.client.callTool("pipeline_contract_info", {});
  }

  async validatePipelineContract({ schema_name, payload_json, payload_path = "" }) {
    return this.client.callTool("validate_pipeline_contract", { schema_name, payload_json, payload_path });
  }

  async workerRegistry() {
    return this.client.callTool("worker_registry", {});
  }

  async workerHealth(worker, timeout_seconds = 30) {
    return this.client.callTool("worker_health", { worker, timeout_seconds });
  }

  async executeWorkerJob(worker, request_path, timeout_seconds = 14400) {
    return this.client.callTool("execute_worker_job", { worker, request_path, timeout_seconds }, Math.max(30000, timeout_seconds * 1000));
  }

  async health() {
    const contract = await this.pipelineContractInfo();
    return {
      status: "ok",
      backend: "real_mcp",
      transport: "stdio",
      mcp_command: this.command,
      schema_version: contract.schema_version,
      contract_info: contract
    };
  }

  async close() {
    await this.client.close();
  }
}

export { DEFAULT_MCP_COMMAND, DEFAULT_MCP_ROOT };
