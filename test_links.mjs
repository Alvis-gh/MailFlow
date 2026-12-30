import { test } from "node:test";
import assert from "node:assert/strict";
import { messageParts } from "./src/links.mjs";
test("named links preserve the target and surrounding text", () => {
  const links = messageParts(
    "管理应用<https://example.org/a?b=1&x=2>\n也可以选择退出<https://example.org/out>或修改。\n隐私声明<https://example.org/privacy>",
  );
  assert.deepEqual(
    links.filter((p) => p.href).map((p) => p.text),
    ["管理应用", "退出", "隐私声明"],
  );
  assert.equal(links[0].href, "https://example.org/a?b=1&x=2");
  assert.equal(
    links.map((p) => p.text).join(""),
    "管理应用\n也可以选择退出或修改。\n隐私声明",
  );
});
test("masked addresses collapse, unrelated text stays", () => {
  assert.equal(
    messageParts("a**b@example.org<mailto:a**b@example.org>。")
      .map((p) => p.text)
      .join(""),
    "a**b@example.org。",
  );
});
test("bare URLs, punctuation, credentials and non-web schemes", () => {
  const links = messageParts(
    "看 https://example.org/p?q=1。<javascript:alert(1)> <https://user@example.org/>",
  );
  assert.deepEqual(
    links.filter((p) => p.href).map((p) => p.href),
    ["https://example.org/p?q=1"],
  );
  assert.ok(links.at(-1).text.includes("。"));
});
