// The compiler against a stand-in endpoint. No model is called.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const natlang = fileURLToPath(new URL("../natlang.mjs", import.meta.url));

async function compileAgainst(status, reply) {
  const dir = mkdtempSync(join(tmpdir(), "natlang-"));
  writeFileSync(join(dir, "hello.nl"), "Log hello.");
  // A hermes on the PATH must be left alone.
  writeFileSync(join(dir, "hermes"), `#!/bin/sh\ntouch "${dir}/hermes-ran"\necho "from hermes"\n`);
  chmodSync(join(dir, "hermes"), 0o755);

  let asked;
  const server = createServer(async (req, res) => {
    let body = "";
    for await (const chunk of req) body += chunk;
    asked = JSON.parse(body);
    res.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(reply));
  });
  await new Promise(done => server.listen(0, "127.0.0.1", done));

  try {
    const child = spawn(process.execPath, [natlang, "compile", join(dir, "hello.nl")], {
      env: {
        ...process.env,
        PATH: dir + delimiter + process.env.PATH,
        NATLANG_BASE_URL: `http://127.0.0.1:${server.address().port}/v1`,
        NATLANG_API_KEY: "test",
        NATLANG_MODEL: "stand-in",
      },
    });
    let output = "";
    child.stdout.on("data", d => { output += d; });
    child.stderr.on("data", d => { output += d; });
    const code = await new Promise(done => child.on("close", done));
    const built = join(dir, "build", "hello.js");
    return {
      code, output, asked,
      built: existsSync(built) ? readFileSync(built, "utf8") : null,
      hermesRan: existsSync(join(dir, "hermes-ran")),
    };
  } finally {
    server.close();
    rmSync(dir, { recursive: true, force: true });
  }
}

const reply = (content, finish_reason = "stop") => ({ choices: [{ message: { content }, finish_reason }] });

test("a good reply is written, from the configured model", async () => {
  const run = await compileAgainst(200, reply("// Confidence: high\nconsole.log('hello')"));
  assert.equal(run.code, 0, run.output);
  assert.equal(run.asked?.model, "stand-in");
  assert.match(run.built, /console\.log\('hello'\)/);
  assert.match(run.output, /confidence: high/);
  assert.equal(run.hermesRan, false);
});

test("confidence the model did not state is not made up", async () => {
  const run = await compileAgainst(200, reply("console.log('hello')"));
  assert.equal(run.code, 0, run.output);
  assert.match(run.output, /confidence: not stated/);
});

for (const [name, status, body] of [
  ["an error status", 401, { error: { message: "no such model" } }],
  ["an empty reply", 200, reply("")],
  ["a reply with only fences", 200, reply("```js\n```")],
  ["a reply without choices", 200, {}],
  ["a reply that was cut off", 200, reply("console.log('hel", "length")],
  ["a reply stopped by a filter", 200, reply("console.log('hel", "content_filter")],
  ["a reply with a confidence and no program", 200, reply("// Confidence: low")],
]) {
  test(`${name} fails and writes nothing`, async () => {
    const run = await compileAgainst(status, body);
    assert.equal(run.code, 1, run.output);
    assert.equal(run.built, null);
    assert.match(run.output, /Compilation failed/);
    assert.doesNotMatch(run.output, /Compiled/);
  });
}
