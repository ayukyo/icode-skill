import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import {
  WorkerClient,
  errorResult,
  loadSchema,
  schemaCommand,
  toolCallResult,
  toolDescriptors,
  validateSchema,
  workerCommand,
} from "../src/server.mjs";

const SCHEMA = {
  contract_version: 1,
  server: "icode-local",
  tools: [
    {
      name: "echo",
      description: "echo",
      read_only: true,
      deterministic: true,
      network: false,
      async: false,
      inputSchema: { type: "object", properties: { text: { type: "string" } } },
      outputSchema: {
        type: "object",
        properties: { answer: {}, confidence: {} },
        required: ["answer"],
      },
      annotations: { readOnlyHint: true },
    },
  ],
};

test("loadSchema reads a JSON file", async () => {
  const directory = await mkdtemp(join(tmpdir(), "icode-node-proxy-"));
  try {
    const path = join(directory, "schema.json");
    await writeFile(path, JSON.stringify(SCHEMA), "utf8");
    assert.equal(loadSchema(path).server, "icode-local");
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test("validateSchema accepts any named server contract", () => {
  assert.equal(validateSchema(SCHEMA).length, 1);
  assert.equal(validateSchema({ ...SCHEMA, server: "cheap-research" }).length, 1);
  assert.throws(() => validateSchema({ ...SCHEMA, contract_version: 2 }),
    /contract_version/);
  assert.throws(() => validateSchema({ ...SCHEMA, server: "" }), /name its server/);
  const duplicate = structuredClone(SCHEMA);
  duplicate.tools.push(structuredClone(SCHEMA.tools[0]));
  assert.throws(() => validateSchema(duplicate), /duplicate tool/);
});

test("toolDescriptors preserves names, schemas and annotations", () => {
  const [tool] = toolDescriptors(SCHEMA.tools);
  assert.equal(tool.name, "echo");
  assert.equal(tool.inputSchema.type, "object");
  assert.equal(tool.outputSchema.required[0], "answer");
  assert.equal(tool.annotations.readOnlyHint, true);
});

test("toolCallResult mirrors FastMCP structured content", () => {
  const tool = { name: "echo", outputSchema: SCHEMA.tools[0].outputSchema };
  const result = { answer: "ok", confidence: 1.0 };
  const mapped = toolCallResult(result, tool);
  assert.equal(mapped.isError, false);
  assert.deepEqual(mapped.structuredContent, result);
  assert.equal(JSON.parse(mapped.content[0].text).answer, "ok");
});

test("toolCallResult keeps error_code as normal structured content", () => {
  const tool = { name: "fail_tool" };
  const result = { error_code: "bad", error: "nope", confidence: null };
  const mapped = toolCallResult(result, tool);
  assert.equal(mapped.isError, false);
  assert.deepEqual(mapped.structuredContent, result);
});

test("toolCallResult rejects output that violates outputSchema", () => {
  const tool = {
    name: "validated",
    outputSchema: {
      type: "object",
      properties: { answer: { type: "number" } },
      required: ["answer"],
    },
  };
  const mapped = toolCallResult({ answer: "not-a-number" }, tool);
  assert.equal(mapped.isError, true);
  assert.match(mapped.content[0].text, /output_validation_failed/);
});

test("toolCallResult rejects non-object results", () => {
  const mapped = toolCallResult("text", { name: "scalar" });
  assert.equal(mapped.isError, true);
  assert.match(mapped.content[0].text, /invalid_tool_result/);
});

test("errorResult is an MCP error without structured content", () => {
  const mapped = errorResult("unknown_tool", "missing");
  assert.equal(mapped.isError, true);
  assert.equal(mapped.structuredContent, undefined);
  assert.equal(JSON.parse(mapped.content[0].text).error_code, "unknown_tool");
});

test("schemaCommand prefers the explicit command override", () => {
  assert.deepEqual(
    schemaCommand({ override: JSON.stringify(["python", "worker.py", "manifest"]) }),
    ["python", "worker.py", "manifest"],
  );
  assert.deepEqual(
    schemaCommand({ python: "python", cli: "cli.py" }),
    ["python", "cli.py", "--compact", "dump-manifest"],
  );
  assert.throws(() => schemaCommand({ override: "not-json" }), /not valid JSON/);
});

test("workerCommand puts --config before the worker subcommand", () => {
  assert.deepEqual(
    workerCommand({ python: "python", cli: "cli.py", config: "config.json", override: "" }),
    ["python", "cli.py", "--config", "config.json", "worker"],
  );
  assert.deepEqual(
    workerCommand({ override: JSON.stringify(["node", "fake.mjs"]) }),
    ["node", "fake.mjs"],
  );
});

test("WorkerClient forwards calls and worker errors", async () => {
  const directory = await mkdtemp(join(tmpdir(), "icode-node-proxy-"));
  const fake = join(directory, "fake-worker.mjs");
  await writeFile(fake, `
import { createInterface } from "node:readline";
const rl = createInterface({ input: process.stdin });
rl.on("line", (line) => {
  const request = JSON.parse(line);
  if (request.tool === "slow") return;
  if (request.tool === "fail") {
    process.stdout.write(JSON.stringify({
      id: request.id, ok: false,
      error: { code: "bad", message: "nope" },
    }) + "\\n");
    return;
  }
  process.stdout.write(JSON.stringify({
    id: request.id, ok: true,
    result: { answer: request.tool, confidence: 1.0 },
  }) + "\\n");
});
`, "utf8");
  const client = new WorkerClient([process.execPath, fake], {
    cwd: directory,
    timeoutMs: 2000,
  });
  try {
    const response = await client.request("echo", { text: "hi" });
    assert.equal(response.ok, true);
    assert.equal(response.result.answer, "echo");

    const failed = await client.request("fail", {});
    assert.equal(failed.ok, false);
    assert.equal(failed.error.code, "bad");
  } finally {
    client.stop();
    await rm(directory, { recursive: true, force: true });
  }
});

test("WorkerClient times out and stops the worker", async () => {
  const directory = await mkdtemp(join(tmpdir(), "icode-node-proxy-"));
  const fake = join(directory, "slow-worker.mjs");
  await writeFile(fake, `
import { createInterface } from "node:readline";
createInterface({ input: process.stdin });
`, "utf8");
  const client = new WorkerClient([process.execPath, fake], {
    cwd: directory,
    timeoutMs: 100,
  });
  try {
    await assert.rejects(
      () => client.request("slow", {}),
      (error) => error.code === "worker_timeout",
    );
  } finally {
    client.stop();
    await rm(directory, { recursive: true, force: true });
  }
});
