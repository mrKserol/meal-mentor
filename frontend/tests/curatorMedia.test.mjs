import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const code = ts.transpile(readFileSync(new URL("../src/utils/privateMedia.ts", import.meta.url), "utf8"),
  { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 });
const { privateMediaPath } = await import("data:text/javascript," + encodeURIComponent(code));

test("only fixed media paths are sent through the authenticated API", () => {
  const path = "/media/meal_photos/3/thumbs/" + "a".repeat(32) + "_thumb.jpg";
  assert.equal(privateMediaPath("https://old.invalid" + path), path);
  assert.equal(privateMediaPath(path), path);
  for (const unsafe of ["//evil.invalid", "/admin/users", "/media/additives/1/../../admin", "javascript:void(0)"]) {
    assert.equal(privateMediaPath(unsafe), null);
  }
});
