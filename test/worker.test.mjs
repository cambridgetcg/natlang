import assert from "node:assert/strict";
import { test } from "node:test";

import worker from "../worker.js";

test("the page does not compile, and its status says so", async () => {
  const refused = await worker.fetch(new Request("https://natlang.example/api/compile", { method: "POST" }));
  assert.equal(refused.status, 501);
  assert.match((await refused.json()).error, /local compiler/);

  const page = await worker.fetch(new Request("https://natlang.example/"));
  assert.equal(page.status, 200);
});
