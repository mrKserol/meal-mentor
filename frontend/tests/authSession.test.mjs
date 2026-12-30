import assert from "node:assert/strict";
import test from "node:test";
import axios from "axios";
import { createServer } from "vite";

const token = (sub, suffix) => `eyJhbGciOiJIUzI1NiJ9.${Buffer.from(JSON.stringify({ sub: String(sub), exp: 9999999999, suffix })).toString("base64url")}.test`;
const old = token(1, "old");
const fresh = token(1, "fresh");
const other = token(2, "other");
const atk = "meal_mentor_access_token";
const rtk = "meal_mentor_refresh_token";

async function withClient(run) {
  const storage = new Map([[atk, old], [rtk, "refresh-old"]]);
  const priorStorage = globalThis.localStorage;
  const priorWindow = globalThis.window;
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
    getItem: (key) => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: (key) => storage.delete(key),
  }});
  globalThis.window = new EventTarget();
  const vite = await createServer({
    configFile: false,
    define: { "import.meta.env.VITE_API_URL": JSON.stringify("http://127.0.0.1:1") },
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, ws: false, watch: null },
  });
  try {
    const {authClient} = await vite.ssrLoadModule("/src/api/authApi.ts");
    await run(authClient, storage);
  } finally {
    await vite.close();
    Object.defineProperty(globalThis, "localStorage", { configurable: true, value: priorStorage });
    globalThis.window = priorWindow;
  }
}
function reply(config, status, data = {}) {
  const response = { config, status, statusText: String(status), headers: {}, data };
  if (status >= 400) throw new axios.AxiosError(`HTTP ${status}`, undefined, config, undefined, response);
  return response;
}
const headers = (accessToken = old) => ({ headers: { Authorization: `Bearer ${accessToken}` } });

test("concurrent expired protected requests refresh once and each retries once; stale props use the new token", async () => {
  await withClient(async (client, storage) => {
    let refreshes = 0;
    const successful = [];
    const rejected = [];
    client.defaults.adapter = async (config) => {
      if (config.url === "/auth/refresh") {
        refreshes++;
        await new Promise(resolve => setTimeout(resolve, 10));
        return reply(config, 200, { access_token: fresh, refresh_token: "refresh-new" });
      }
      if (config.headers.get("Authorization") !== `Bearer ${fresh}`) {
        rejected.push(config.url);
        return reply(config, 401);
      }
      successful.push(config.url);
      return reply(config, 200, { ok: true });
    };
    await Promise.all([
      client.post("/users/me/ingredients/resolve", { name: "рис" }, headers()),
      client.patch("/users/me/meals/123", { ingredients: { rice: 200 } }, headers()),
    ]);
    assert.equal(refreshes, 1);
    assert.equal(storage.get(atk), fresh);
    assert.equal(storage.get(rtk), "refresh-new");
    assert.equal(rejected.length, 2);
    assert.deepEqual(successful.sort(), ["/users/me/ingredients/resolve", "/users/me/meals/123"]);
    await client.get("/users/me", headers());
    assert.equal(refreshes, 1);
    assert.equal(rejected.length, 2);
  });
});

test("temporary refresh network failure does not clear the session or retry a mutation", async () => {
  await withClient(async (client, storage) => {
    let mutations = 0;
    let refreshes = 0;
    let online = false;
    client.defaults.adapter = async (config) => {
      if (config.url === "/auth/refresh") {
        refreshes++;
        if (!online) throw new axios.AxiosError("Network Error", "ERR_NETWORK", config);
        return reply(config, 200, { access_token: fresh, refresh_token: "refresh-new" });
      }
      mutations++;
      return config.headers.get("Authorization") === `Bearer ${fresh}` ? reply(config, 200) : reply(config, 401);
    };
    await assert.rejects(client.patch("/users/me/meals/123", {}, headers()));
    assert.equal(storage.get(atk), old);
    assert.equal(storage.get(rtk), "refresh-old");
    assert.equal(mutations, 1);
    assert.equal(refreshes, 1);
    online = true;
    await client.patch("/users/me/meals/123", {}, headers());
    assert.equal(refreshes, 2);
    assert.equal(storage.get(atk), fresh);
  });
});

test("revoked refresh ends the session, while public auth and forbidden requests are not refreshed", async () => {
  await withClient(async (client, storage) => {
    let refreshes = 0;
    client.defaults.adapter = async config => {
      if (config.url === "/auth/refresh") { refreshes++; return reply(config, 401); }
      if (config.url === "/admin/users") return reply(config, 403);
      return reply(config, 401);
    };
    await assert.rejects(client.post("/auth/login", {}));
    await assert.rejects(client.get("/admin/users", headers()));
    assert.equal(refreshes, 0);
    await assert.rejects(client.get("/users/me", headers()));
    assert.equal(refreshes, 1);
    assert.equal(storage.has(atk), false);
    assert.equal(storage.has(rtk), false);
  });
});

test("stale UI from another account cannot send a write under the new account", async () => {
  await withClient(async (client, storage) => {
    storage.set(atk, other);
    let requests = 0;
    client.defaults.adapter = async config => { requests++; return reply(config, 200); };
    await assert.rejects(client.patch("/users/me/meals/123", {}, headers()));
    assert.equal(requests, 0);
  });
});


test("a second 401 stops after one refresh and one retry", async () => {
  await withClient(async (client, storage) => {
    let refreshes = 0, requests = 0;
    client.defaults.adapter = async config => {
      if (config.url === "/auth/refresh") { refreshes++; return reply(config, 200, {access_token:fresh,refresh_token:"refresh-new"}); }
      requests++; return reply(config, 401);
    };
    await assert.rejects(client.post("/users/me/context", {}, headers()));
    assert.equal(refreshes, 1); assert.equal(requests, 2); assert.equal(storage.has(atk), false);
  });
});

test("a refresh finishing after sign-out cannot restore tokens or replay a write", async () => {
  await withClient(async (client, storage) => {
    let entered, finish;
    const started = new Promise(resolve => { entered=resolve; });
    const release = new Promise(resolve => { finish=resolve; });
    let requests=0;
    client.defaults.adapter = async config => {
      if (config.url === "/auth/refresh") { entered(); await release; return reply(config,200,{access_token:fresh,refresh_token:"refresh-new"}); }
      requests++; return reply(config,401);
    };
    const pending = client.patch("/users/me/meals/123", {}, headers());
    await started;
    storage.delete(atk); storage.delete(rtk);
    finish();
    await assert.rejects(pending);
    assert.equal(storage.has(atk),false); assert.equal(storage.has(rtk),false); assert.equal(requests,1);
  });
});
