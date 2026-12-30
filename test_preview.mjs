import test from "node:test";
import assert from "node:assert/strict";
import { previewType, rasterType } from "./src/preview.mjs";
test("only small text and bounded raster files", () => {
  assert.equal(previewType("中文.TXT", 524288), "text");
  assert.equal(previewType("photo.JPG", 8388608), "image");
  for (const [name, size] of [
    ["x.txt", 524289],
    ["x.jpg", 8388609],
    ["a.svg", 2],
    ["a.png.html", 1],
    ["x.md", 0],
  ])
    assert.equal(previewType(name, size), "");
});
test("images require matching raster signatures", () => {
  assert.equal(rasterType(Uint8Array.of(255, 216, 255)), "image/jpeg");
  assert.throws(() =>
    rasterType(new TextEncoder().encode("<svg onload=alert(1)>")),
  );
});
