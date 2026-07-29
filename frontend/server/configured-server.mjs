import { createMockMcpServer } from "./mock-mcp-core.mjs";
import { createRealMcpServer } from "./real-mcp-server.mjs";

export const BACKEND_MODES = new Set(["mock", "real_mcp"]);

export function configuredBackendMode(value = process.env.HUNYUAN3D_BACKEND || "mock") {
  if (!BACKEND_MODES.has(value)) {
    throw new Error(`Unsupported HUNYUAN3D_BACKEND=${value}; choose mock or real_mcp explicitly`);
  }
  return value;
}

export function createConfiguredServer({ backendMode = configuredBackendMode(), logger = () => {}, ...options } = {}) {
  if (backendMode === "mock") return createMockMcpServer({ logger, ...options });
  if (backendMode === "real_mcp") return createRealMcpServer({ logger, ...options });
  throw new Error(`Unsupported backend mode: ${backendMode}`);
}
