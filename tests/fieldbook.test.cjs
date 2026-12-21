const test = require("node:test");
const assert = require("node:assert/strict");
const labs = require("../public/assets/fieldbook.js");
const catalog = require("../content/fieldbook.json");
test("model IDs stay aligned with public cards", () => {
  assert.equal(labs.length, 100);
  assert.equal(new Set(catalog.map((row) => row[0])).size, 10);
  assert.equal(new Set(labs.map((l) => l.title)).size, 100);
  assert.deepEqual(
    labs.map((l) => l.title),
    catalog.map((row) => row[1]),
  );
});
test("electoral, geographic and calendar edge cases", () => {
  const result = (id, ...args) => labs[id - 1].run(...args)[0];
  assert.equal(result(1, 8), "Tie");
  assert.equal(result(3, [1, 2, 3, 7, 8]), "2 of 2 seats for A");
  assert.equal(result(12, 52, 26), "Both tests pass");
  assert.equal(result(12, 52, 27), "Two-thirds test fails");
  assert.equal(result(31, 13), "4 blocks to the farthest home");
  assert.equal(result(33, [6, 7, 8, 9, 10]), "Route severed");
  assert.equal(result(33, [6, 7, 9, 10]), "Still connected");
  assert.equal(result(83, "2024-02-01"), "2024-03-02");
  assert.equal(result(99, 5, 29), "23:59 UTC · previous day");
});
