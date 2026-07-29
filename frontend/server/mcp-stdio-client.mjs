import { spawn } from "node:child_process";

export class McpProtocolError extends Error {
  constructor(message, details = {}) {
    super(message);
    this.name = "McpProtocolError";
    this.details = details;
  }
}

export class McpStdioClient {
  constructor({
    command,
    cwd,
    timeoutMs = 30000,
    clientName = "hunyuan3d-webui",
    clientVersion = "0.2.0",
    spawnImpl = spawn
  }) {
    this.command = command;
    this.cwd = cwd;
    this.timeoutMs = timeoutMs;
    this.clientName = clientName;
    this.clientVersion = clientVersion;
    this.spawnImpl = spawnImpl;
    this.process = null;
    this.buffer = "";
    this.nextId = 1;
    this.pending = new Map();
    this.initialized = false;
    this.stderrTail = "";
  }

  async initialize() {
    if (this.initialized) return;
    if (!this.process) this.startProcess();
    await this.requestRaw("initialize", {
      protocolVersion: "2024-11-05",
      capabilities: {},
      clientInfo: { name: this.clientName, version: this.clientVersion }
    });
    this.sendNotification("notifications/initialized", {});
    this.initialized = true;
  }

  async callTool(name, args = {}, timeoutMs = this.timeoutMs) {
    await this.initialize();
    const response = await this.requestRaw("tools/call", { name, arguments: args }, timeoutMs);
    if (response.error) throw new McpProtocolError(`MCP tool ${name} failed`, response.error);
    const result = response.result ?? {};
    if (result.isError) throw new McpProtocolError(`MCP tool ${name} returned an error`, result);
    return decodeToolResult(result);
  }

  startProcess() {
    if (this.process) return;
    this.process = this.spawnImpl(this.command, [], {
      cwd: this.cwd,
      env: process.env,
      stdio: ["pipe", "pipe", "pipe"]
    });
    this.process.stdout.setEncoding("utf8");
    this.process.stderr.setEncoding("utf8");
    this.process.stdout.on("data", (chunk) => this.consumeStdout(chunk));
    this.process.stderr.on("data", (chunk) => {
      this.stderrTail = `${this.stderrTail}${chunk}`.slice(-8000);
    });
    this.process.on("error", (processError) => this.failPending(processError));
    this.process.on("exit", (code, signal) => {
      const detail = new Error(`MCP process exited (code=${code ?? "null"}, signal=${signal ?? "none"})`);
      this.failPending(detail);
      this.process = null;
      this.initialized = false;
    });
  }

  consumeStdout(chunk) {
    this.buffer += chunk;
    const lines = this.buffer.split("\n");
    this.buffer = lines.pop() ?? "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      let message;
      try {
        message = JSON.parse(trimmed);
      } catch {
        continue;
      }
      if (message.id === undefined || message.id === null) continue;
      const pending = this.pending.get(message.id);
      if (!pending) continue;
      this.pending.delete(message.id);
      clearTimeout(pending.timer);
      pending.resolve(message);
    }
  }

  requestRaw(method, params = {}, timeoutMs = this.timeoutMs) {
    if (!this.process?.stdin?.writable) return Promise.reject(new Error("MCP stdio process is not running"));
    const id = this.nextId++;
    const request = { jsonrpc: "2.0", id, method, params };
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`MCP request timed out: ${method}`));
      }, timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      this.process.stdin.write(`${JSON.stringify(request)}\n`);
    });
  }

  sendNotification(method, params = {}) {
    if (!this.process?.stdin?.writable) throw new Error("MCP stdio process is not running");
    this.process.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", method, params })}\n`);
  }

  failPending(error) {
    for (const pending of this.pending.values()) {
      clearTimeout(pending.timer);
      pending.reject(error);
    }
    this.pending.clear();
  }

  async close() {
    this.failPending(new Error("MCP stdio client closed"));
    if (!this.process) return;
    const child = this.process;
    this.process = null;
    this.initialized = false;
    child.kill();
  }
}

function decodeToolResult(result) {
  if (result.structuredContent !== undefined) return result.structuredContent;
  const text = (result.content ?? []).find((item) => item.type === "text")?.text;
  if (typeof text !== "string") return result;
  try {
    return JSON.parse(text);
  } catch {
    return { content: result.content, text };
  }
}
