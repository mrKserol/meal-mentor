import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "vite";

test("lost responses keep the same UUID across reload, account changes and corrections", async () => {
  const values = new Map();
  Object.defineProperty(globalThis, "localStorage", { configurable:true,value:{
    getItem:k=>values.get(k)??null, setItem:(k,v)=>values.set(k,v), removeItem:k=>values.delete(k),
  }});
  const tab = () => {
    const entries = new Map();
    return {getItem:k=>entries.get(k)??null, setItem:(k,v)=>entries.set(k,v), removeItem:k=>entries.delete(k)};
  };
  const first = tab();
  Object.defineProperty(globalThis, "sessionStorage", { configurable:true, writable:true, value:first });
  const vite = await createServer({
    configFile: false,
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, ws: false, watch: null },
  });
  const token = sub => "a."+Buffer.from(JSON.stringify({sub})).toString("base64url")+".b";
  try {
    const {withAIIntent} = await vite.ssrLoadModule("/src/api/aiIntent.ts");
    for (const kind of ["chat","additive","label","estimate"]) {
      const input = kind === "label" ? new Blob(["personal"]) : "personal";
      let lost;
      await assert.rejects(withAIIntent(token("1"),kind,input,async id=>{lost=id;throw Error("lost");}));
      assert.ok(lost);
      assert.ok(!JSON.stringify([...values]).includes("personal"));
      const send = async id=>id;
      assert.notEqual(await withAIIntent(token("2"),kind,input,send),lost);
      assert.notEqual(await withAIIntent(token("1"),kind,"corrected",send),lost);
      globalThis.sessionStorage = tab();
      assert.equal(await withAIIntent(token("1"),kind,input,send),lost);
      globalThis.sessionStorage = first;
      const restored = await vite.ssrLoadModule("/src/api/aiIntent.ts?reload");
      assert.equal(await restored.withAIIntent(token("1"),kind,input,send),lost);
      assert.notEqual(await withAIIntent(token("1"),kind,input,send),lost);
    }
  } finally { await vite.close(); }
});
