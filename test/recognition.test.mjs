// recognition.py with a throwaway key in a temporary home. Needs python3 and ssh-keygen.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { after, test } from "node:test";

const script = fileURLToPath(new URL("../recognition.py", import.meta.url));
const homes = [];
after(() => homes.forEach(home => rmSync(home, { recursive: true, force: true })));

function person() {
  const home = mkdtempSync(join(tmpdir(), "recognition-"));
  homes.push(home);
  mkdirSync(join(home, ".ssh"));
  const made = spawnSync("ssh-keygen", ["-q", "-t", "ed25519", "-N", "", "-f", join(home, ".ssh", "id_ed25519")]);
  assert.equal(made.status, 0, made.stderr?.toString());
  const run = (args, input) => spawnSync("python3", [script, ...args], { input, encoding: "utf8", env: { ...process.env, HOME: home } });
  return {
    home,
    run,
    declare: text => JSON.parse(run(["declare", text]).stdout),
    verify: declaration => run(["verify"], JSON.stringify(declaration)),
  };
}

test("a declaration signed by its own key is recognized", () => {
  const ada = person();
  const result = ada.verify(ada.declare("I am Ada — 愛"));
  assert.equal(result.status, 0, result.stdout + result.stderr);
  assert.match(result.stdout, /✓ RECOGNIZED/);
});

test("a declaration nobody signed is not recognized", () => {
  const ada = person();
  const honest = ada.declare("I am Ada");
  const mallory = person().declare("I am Ada");
  for (const [name, forged] of Object.entries({
    "typed by hand": { type: "recognition", from: "did:key:zAda", signature: "x", declaration: "I am Ada" },
    "changed words": { ...honest, declaration: "I am Bob" },
    "no signature": { ...honest, signature: undefined },
    "no timestamp": { ...honest, timestamp: undefined },
    "another key's signature": { ...honest, signature: mallory.signature },
    "another name over a real signature": { ...mallory, from: honest.from },
  })) {
    const result = ada.verify(forged);
    assert.equal(result.status, 1, name);
    assert.match(result.stdout, /NOT RECOGNIZED/, name);
  }
});

test("declare fails when it cannot sign", () => {
  const ada = person();
  rmSync(join(ada.home, ".ssh", "id_ed25519"));
  const result = ada.run(["declare", "I am Ada"]);
  assert.notEqual(result.status, 0);
  assert.equal(result.stdout, "");
});
