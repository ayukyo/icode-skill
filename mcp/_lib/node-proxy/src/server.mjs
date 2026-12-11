#!/usr/bin/env node
/**
 * MCP stdio proxy for icode-local.
 *
 * The proxy is a transport adapter only: it exposes the tool contract produced
 * by `cli.py dump-manifest` and forwards every call to the existing synchronous
 * Python worker over newline-delimited JSON.  It never creates an asyncio event
 * loop and therefore does not depend on a usable loopback.
 */
import { spawn, spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath, pathToFileURL } from "node:url";

import Ajv2020 from "ajv/dist/2020.js";
import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { CallToolRequestSchema, ListToolsRequestSchema } from "@modelcontextprotocol/sdk/types.js";

export const CONTRACT_VERSION = 1;
const HERE = dirname(fileURLToPath(import.meta.url));
const DEFAULT_TARGET = resolve(HERE, "..", "..");
const IS_WINDOWS = process.platform === "win32";

const ajv = new Ajv2020({ strict: false, validateFormats: false, allErrors: false });
const validators = new Map();

export class WorkerError extends Error {
  constructor(code, message) {
    super(message);
    this.name = "WorkerError";
    this.code = code;
  }
}

export function loadSchema(path) {
  let text;
  try {
    text = readFileSync(path, "utf8");
  } catch (error) {
    throw new Error(`cannot read tools schema ${path}: ${error.message}`);
  }
  try {
    return JSON.parse(text);
  } catch (error) {
    throw new Error(`tools schema is not valid JSON: ${error.message}`);
  }
}

export function schemaCommand({ python, cli, override } = {}) {
  const raw = override ?? process.env.ICODE_LOCAL_SCHEMA_COMMAND;
  if (raw) {
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (error) {
      throw new Error(`ICODE_LOCAL_SCHEMA_COMMAND is not valid JSON: ${error.message}`);
    }
    if (!Array.isArray(parsed) || parsed.length === 0
        || parsed.some((item) => typeof item !== "string")) {
      throw new Error("ICODE_LOCAL_SCHEMA_COMMAND must be a non-empty string array");
    }
    return parsed;
  }
  if (!python || !cli) {
    throw new Error("python and cli paths are required to generate the tools schema");
  }
  return [python, cli, "--compact", "dump-manifest"];
}

export function generateSchema(command, cwd = DEFAULT_TARGET) {
  if (!Array.isArray(command) || command.length === 0
      || command.some((item) => typeof item !== "string")) {
    throw new Error("schema command must be a non-empty string array");
  }
  const [program, ...args] = command;
  let result;
  try {
    result = spawnSync(program, args, {
      cwd,
      env: process.env,
      encoding: "utf8",
      timeout: 60_000,
      windowsHide: true,
    });
  } catch (error) {
    throw new Error(`cannot generate tools schema: ${error.message}`);
  }
  if (result.error) {
    throw new Error(`cannot generate tools schema: ${result.error.message}`);
  }
  if (result.status !== 0) {
    throw new Error(
      `schema command exited ${result.status}: ${(result.stderr || "").slice(-500)}`);
  }
  try {
    return JSON.parse(result.stdout);
  } catch (error) {
    throw new Error(`generated tools schema is not valid JSON: ${error.message}`);
  }
}

export function loadOrGenerateSchema({
  schemaPath, python, cli, cwd = DEFAULT_TARGET, command,
} = {}) {
  if (schemaPath) {
    try {
      return loadSchema(schemaPath);
    } catch (error) {
      process.stderr.write(
        `icode-local node proxy: ${error.message}; regenerating from the schema command\n`);
    }
  }
  return generateSchema(command || schemaCommand({ python, cli }), cwd);
}

export function validateSchema(data) {
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new Error("tools schema must be a JSON object");
  }
  if (data.contract_version !== CONTRACT_VERSION) {
    throw new Error(
      `tools schema contract_version ${data.contract_version} != ${CONTRACT_VERSION}`);
  }
  if (typeof data.server !== "string" || !data.server) {
    throw new Error("tools schema must name its server");
  }
  if (!Array.isArray(data.tools)) {
    throw new Error("tools schema must contain a tools array");
  }
  const names = new Set();
  for (const tool of data.tools) {
    if (!tool || typeof tool !== "object" || typeof tool.name !== "string" || !tool.name) {
      throw new Error("every tool must have a non-empty name");
    }
    if (names.has(tool.name)) {
      throw new Error(`duplicate tool: ${tool.name}`);
    }
    names.add(tool.name);
    if (!tool.inputSchema || typeof tool.inputSchema !== "object"
        || tool.inputSchema.type !== "object") {
      throw new Error(`${tool.name}.inputSchema must be an object schema`);
    }
    if (tool.outputSchema !== undefined && tool.outputSchema !== null
        && (typeof tool.outputSchema !== "object"
            || tool.outputSchema.type !== "object")) {
      throw new Error(`${tool.name}.outputSchema must be an object schema`);
    }
    for (const key of ["read_only", "deterministic", "network", "async"]) {
      if (typeof tool[key] !== "boolean") {
        throw new Error(`${tool.name}.${key} must be a boolean`);
      }
    }
    if (tool.annotations !== undefined && tool.annotations !== null
        && typeof tool.annotations !== "object") {
      throw new Error(`${tool.name}.annotations must be an object`);
    }
  }
  return data.tools;
}

export function toolDescriptors(tools) {
  return tools.map((tool) => {
    const descriptor = { name: tool.name, inputSchema: tool.inputSchema };
    if (typeof tool.description === "string") {
      descriptor.description = tool.description;
    }
    if (tool.outputSchema) {
      descriptor.outputSchema = tool.outputSchema;
    }
    if (tool.annotations) {
      descriptor.annotations = tool.annotations;
    }
    return descriptor;
  });
}

function outputValidator(tool) {
  if (!tool.outputSchema) {
    return null;
  }
  if (!validators.has(tool.name)) {
    validators.set(tool.name, ajv.compile(tool.outputSchema));
  }
  return validators.get(tool.name);
}

export function errorResult(code, message) {
  const payload = { error_code: code, error: message, confidence: null };
  return {
    content: [{ type: "text", text: JSON.stringify(payload) }],
    isError: true,
  };
}

export function toolCallResult(result, tool) {
  if (!result || typeof result !== "object" || Array.isArray(result)) {
    return errorResult("invalid_tool_result", "tool returned a non-object result");
  }
  const validate = outputValidator(tool);
  if (validate && !validate(result)) {
    const detail = ajv.errorsText(validate.errors);
    return errorResult("output_validation_failed", `Output validation error: ${detail}`);
  }
  return {
    content: [{ type: "text", text: JSON.stringify(result, null, 2) }],
    structuredContent: result,
    isError: false,
  };
}

export function workerCommand({ python, cli, config, override } = {}) {
  const raw = override ?? process.env.ICODE_LOCAL_WORKER_COMMAND;
  if (raw) {
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (error) {
      throw new Error(`ICODE_LOCAL_WORKER_COMMAND is not valid JSON: ${error.message}`);
    }
    if (!Array.isArray(parsed) || parsed.length === 0
        || parsed.some((item) => typeof item !== "string")) {
      throw new Error("ICODE_LOCAL_WORKER_COMMAND must be a non-empty string array");
    }
    return parsed;
  }
  if (!python || !cli) {
    throw new Error("python and cli paths are required to start the worker");
  }
  const args = [];
  if (config) {
    args.push("--config", config);
  }
  args.push("worker");
  return [python, cli, ...args];
}

export function defaultPython(target = DEFAULT_TARGET) {
  return IS_WINDOWS
    ? join(target, ".venv", "Scripts", "python.exe")
    : join(target, ".venv", "bin", "python");
}

export class WorkerClient {
  constructor(command, { cwd = DEFAULT_TARGET, timeoutMs = 300_000 } = {}) {
    this.command = command;
    this.cwd = cwd;
    this.timeoutMs = timeoutMs;
    this.child = null;
    this.reader = null;
    this.pending = new Map();
    this.nextId = 0;
    this.queue = Promise.resolve();
  }

  request(tool, args) {
    const run = this.queue.then(() => this._request(tool, args));
    this.queue = run.catch(() => {});
    return run;
  }

  async _ensure() {
    if (this.child && this.child.exitCode === null && !this.child.killed) {
      return this.child;
    }
    this.killSync();
    const [command, ...args] = this.command;
    const child = spawn(command, args, {
      cwd: this.cwd,
      env: process.env,
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
      detached: !IS_WINDOWS,
    });
    this.child = child;
    this.reader = createInterface({ input: child.stdout, crlfDelay: Infinity });
    this.reader.on("line", (line) => this._onLine(line));
    child.stderr.on("data", (chunk) => {
      process.stderr.write(chunk);
    });
    child.on("error", (error) => {
      if (this.child === child) {
        this.child = null;
      }
      this._rejectPending(new WorkerError("worker_spawn_failed", error.message));
    });
    child.on("exit", (code, signal) => {
      if (this.child === child) {
        this.child = null;
      }
      this._rejectPending(
        new WorkerError("worker_exited", `worker exited (code=${code}, signal=${signal})`));
    });
    return child;
  }

  _onLine(line) {
    const text = line.trim();
    if (!text) {
      return;
    }
    let message;
    try {
      message = JSON.parse(text);
    } catch (error) {
      process.stderr.write(`icode-local node proxy: ignoring non-JSON worker line: ${error.message}\n`);
      return;
    }
    const pending = this.pending.get(message.id);
    if (!pending) {
      process.stderr.write(`icode-local node proxy: ignoring response for unknown id ${message.id}\n`);
      return;
    }
    this.pending.delete(message.id);
    clearTimeout(pending.timer);
    pending.resolve(message);
  }

  _rejectPending(error) {
    for (const [id, pending] of this.pending) {
      this.pending.delete(id);
      clearTimeout(pending.timer);
      pending.reject(error);
    }
  }

  async _request(tool, args) {
    const child = await this._ensure();
    const id = ++this.nextId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        this.killSync();
        reject(new WorkerError(
          "worker_timeout", `tool ${tool} timed out after ${this.timeoutMs}ms`));
      }, this.timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      const line = `${JSON.stringify({ id, tool, args })}\n`;
      try {
        child.stdin.write(line, "utf8", (error) => {
          if (!error) {
            return;
          }
          const pending = this.pending.get(id);
          if (pending) {
            this.pending.delete(id);
            clearTimeout(pending.timer);
            pending.reject(new WorkerError("worker_write_failed", error.message));
          }
        });
      } catch (error) {
        this.pending.delete(id);
        clearTimeout(timer);
        reject(new WorkerError("worker_write_failed", error.message));
      }
    });
  }

  killSync() {
    const child = this.child;
    this.child = null;
    if (this.reader) {
      this.reader.close();
      this.reader = null;
    }
    this._rejectPending(new WorkerError("worker_stopped", "worker was stopped"));
    if (!child || child.killed) {
      return;
    }
    if (IS_WINDOWS && child.pid) {
      spawnSync("taskkill", ["/PID", String(child.pid), "/T", "/F"],
        { windowsHide: true, stdio: "ignore" });
      return;
    }
    if (child.pid) {
      try {
        process.kill(-child.pid, "SIGTERM");
        return;
      } catch {
        // Fall through to the direct child signal.
      }
    }
    try {
      child.kill("SIGTERM");
    } catch {
      // The child is already gone.
    }
  }

  stop() {
    this.killSync();
  }
}

function resolveTarget() {
  return process.env.ICODE_LOCAL_TARGET
    ? resolve(process.env.ICODE_LOCAL_TARGET)
    : DEFAULT_TARGET;
}

function parseTimeout() {
  const raw = Number(process.env.ICODE_LOCAL_WORKER_TIMEOUT_SECONDS || "300");
  if (!Number.isFinite(raw) || raw <= 0) {
    return 300_000;
  }
  return Math.floor(raw * 1000);
}

export async function main() {
  const target = resolveTarget();
  const schemaPath = process.env.ICODE_LOCAL_SCHEMA || join(target, "tools_schema.json");
  const python = process.env.ICODE_LOCAL_PYTHON || defaultPython(target);
  const cli = process.env.ICODE_LOCAL_CLI || join(target, "cli.py");
  const config = process.env.ICODE_LOCAL_CONFIG || join(target, "config.json");
  const schema = loadOrGenerateSchema({
    schemaPath, python, cli, cwd: target,
  });
  const tools = validateSchema(schema);
  const descriptors = toolDescriptors(tools);
  const byName = new Map(tools.map((tool) => [tool.name, tool]));
  for (const tool of tools) {
    if (tool.outputSchema) {
      outputValidator(tool);
    }
  }

  const worker = new WorkerClient(
    workerCommand({ python, cli, config }),
    { cwd: target, timeoutMs: parseTimeout() },
  );

  const server = new Server(
    { name: schema.server, version: "1.0.0" },
    { capabilities: { tools: {} } },
  );
  server.onerror = (error) => {
    process.stderr.write(`icode-local node proxy: ${error.message}\n`);
  };

  server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools: descriptors }));
  server.setRequestHandler(CallToolRequestSchema, async (request) => {
    const name = request.params.name;
    const tool = byName.get(name);
    if (!tool) {
      return errorResult("unknown_tool", `unknown tool: ${name}`);
    }
    if (tool.async) {
      return errorResult(
        "requires_event_loop",
        `${name} needs an asyncio event loop; use FastMCP on a loopback-capable host`,
      );
    }
    const args = request.params.arguments && typeof request.params.arguments === "object"
      && !Array.isArray(request.params.arguments)
      ? request.params.arguments
      : {};
    try {
      const response = await worker.request(name, args);
      if (!response || response.ok !== true) {
        const error = response?.error || {};
        return errorResult(error.code || "worker_error",
          error.message || "worker call failed");
      }
      return toolCallResult(response.result, tool);
    } catch (error) {
      return errorResult(error.code || "worker_failed", error.message || String(error));
    }
  });

  const transport = new StdioServerTransport();
  await server.connect(transport);

  let closing = false;
  const shutdown = () => {
    if (closing) {
      return;
    }
    closing = true;
    worker.killSync();
    process.exit(0);
  };
  process.on("SIGINT", shutdown);
  process.on("SIGTERM", shutdown);
  process.stdin.on("end", shutdown);
  process.stdin.on("close", shutdown);
}

const isMain = process.argv[1]
  && pathToFileURL(resolve(process.argv[1])).href === import.meta.url;

if (isMain) {
  main().catch((error) => {
    process.stderr.write(`icode-local node proxy failed: ${error.stack || error.message}\n`);
    process.exit(1);
  });
}
