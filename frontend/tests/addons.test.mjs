import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";
const code = ts.transpile(readFileSync(new URL("../src/utils/addons.ts", import.meta.url), "utf8"),
  { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 });
const { optionStatus, confirmCancellation } = await import("data:text/javascript," + encodeURIComponent(code));

test("cancellation displays identity and consequences before sending", async () => {
  let sent = 0;
  const sub = {user_name:"Вася",plan_name:"Standard", user_id:3};
  await confirmCancellation(sub, text => { assert.match(text,/Вася.*Standard.*Free.*данные останутся/s); return false; }, () => sent++);
  assert.equal(sent,0);
  await confirmCancellation(sub, () => true, () => sent++);
  assert.equal(sent,1);
});
test("included rights suppress separate period and overrides take precedence", () => {
  const x = {included:true,enabled:true,source:"included",ends_at:"2026-01-01"};
  assert.equal(optionStatus(x),"Включено");
  assert.match(optionStatus({...x,source:"manual",enabled:false}),/отключено/i);
});
