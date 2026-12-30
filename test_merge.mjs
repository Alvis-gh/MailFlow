import { test } from "node:test";
import assert from "node:assert/strict";
import { mergePages } from "./src/merge.mjs";
function stream(times, more = true) {
  return {
    rows: new Map(times.map((received) => [received, { received }])),
    more,
    edge: times.at(-1),
  };
}
test("scroll across uneven inboxes and keep messages with matching times", () => {
  const boxes = new Map([
    [1, stream([12, 10])],
    [2, stream([11, 6])],
    [3, stream([2], false)],
  ]);
  assert.deepEqual(mergePages(boxes).next, [1]);
  assert.deepEqual(
    mergePages(boxes).items.map((m) => m.received),
    [12, 11, 10],
  );
  boxes.set(1, stream([12, 10, 10, 6]));
  assert.deepEqual(mergePages(boxes).next, [1, 2]);
  boxes.set(1, stream([12, 10, 6, 4], false));
  boxes.set(2, stream([11, 6, 5], false));
  assert.deepEqual(
    mergePages(boxes).items.map((m) => m.received),
    [12, 11, 10, 6, 6, 5, 4, 2],
  );
  assert.deepEqual(mergePages(boxes).next, []);
});
test("no 30 message limit", () => {
  const many = Array.from({ length: 93 }, (_, i) => 100 - i);
  assert.equal(
    mergePages(new Map([[1, stream(many, false)]])).items.length,
    93,
  );
});
