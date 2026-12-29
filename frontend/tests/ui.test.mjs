import assert from "node:assert/strict";
import test, { after } from "node:test";
import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import postcss from "postcss";
import tailwind from "tailwindcss";
import { readFileSync } from "node:fs";

const server = await createServer({
  configFile: false,
  esbuild: { jsx: "automatic" },
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => server.close());
const ui = await server.ssrLoadModule("/src/components/ui/index.tsx");
const render = (component, props) => renderToStaticMarkup(h(component, props));

test("button variants survive Tailwind extraction and default to non-submit", async () => {
  const styles = readFileSync(new URL("../src/components/ui/styles.css", import.meta.url), "utf8");
  const { css } = await postcss([tailwind("./tailwind.config.ts")]).process(
    styles + "\n@tailwind base;\n@tailwind components;\n@tailwind utilities;", { from: undefined },
  );
  for (const variant of ["primary", "soft", "quiet", "danger"]) {
    const markup = render(ui.Button, { variant });
    assert.match(markup, /type="button"/);
    assert.ok(markup.includes("mm-" + variant));
    assert.ok(css.includes(".mm-" + variant + " {"), variant);
  }
  assert.match(render(ui.IconButton, { label: "Закрыть", busy: true }), /aria-label="Закрыть".*disabled="".*aria-busy="true"/);
});

test("field and select link their labels and validation messages to the control", () => {
  for (const component of [ui.Field, ui.Select]) {
    const markup = render(component, { label: "Значение", id: "amount", hint: "Пример", error: "Обязательное поле" });
    assert.match(markup, /for="amount"/);
    assert.match(markup, /aria-invalid="true"/);
    assert.match(markup, /aria-describedby="amount-message"/);
    assert.match(markup, /id="amount-message" role="alert">Обязательное поле/);
    assert.doesNotMatch(markup, /Пример/);
  }
});

test("feedback and disclosure use native and accessible semantics", () => {
  assert.match(render(ui.LoadingState), /role="status"/);
  assert.match(render(ui.ErrorState, { title: "Ошибка" }), /role="alert"/);
  assert.match(render(ui.EmptyState, { title: "Нет данных" }), /Нет данных/);
  assert.match(render(ui.Disclosure, { summary: "Подробности" }), /<details.*<summary>Подробности/);
});

test("legal links remain public and keyboard accessible", async () => {
  const { StaticRouter } = await import("react-router-dom/server.js");
  const { LegalLinks } = await server.ssrLoadModule("/src/components/legal/LegalLinks.tsx");
  const html = renderToStaticMarkup(h(StaticRouter, { location: "/login" }, h(LegalLinks)));
  assert.match(html, /<nav aria-label="Юридическая информация"/);
  assert.deepEqual([...html.matchAll(/href="([^"]+)"/g)].map(match => match[1]), ["/privacy", "/terms"]);
});

test("consent and help share the complete disclaimer in source order", async () => {
  const { DisclaimerTextBlock } = await server.ssrLoadModule("/src/components/disclaimer/DisclaimerTextBlock.tsx");
  const { DISCLAIMER_PARAGRAPHS } = await server.ssrLoadModule("/src/components/disclaimer/disclaimerText.ts");
  const html = render(DisclaimerTextBlock, {});
  const paragraphs = [...html.matchAll(/<p>.*?<\/p>/g)].map(match => match[0]);
  assert.deepEqual(paragraphs, DISCLAIMER_PARAGRAPHS.map(text => render("p", { children: text })));
});

const dashboard = await server.ssrLoadModule("/src/components/dashboard/summary.ts");

test("dashboard distinguishes missing nutrients from confirmed zero, including mixed partial meals", () => {
  const snapshot = { today: { calories: 0, fat_g: 0 }, today_meals: [{ id: 8 }] };
  const rows = new Map([[8, { nutrition_complete: false, items: [{ calories: null, fat_g: 0 }] }]]);
  assert.equal(dashboard.dayStatus(snapshot, rows), "partial");
  assert.equal(dashboard.shownTotal(snapshot, rows, "calories"), null);
  assert.equal(dashboard.shownTotal(snapshot, rows, "fat_g"), 0);
  rows.get(8).items.push({ calories: 0, fat_g: null });
  assert.equal(dashboard.shownTotal(snapshot, rows, "calories"), 0);
  snapshot.today.calories = 23.625;
  assert.equal(dashboard.shownTotal(snapshot, rows, "calories"), 23.625);
});

test("dashboard matches records by id and treats absent day details separately from legacy records", () => {
  const snapshot = { today: { calories: 0 }, today_meals: [{ id: 8 }] };
  const rows = new Map([[7, { nutrition_complete: true }]]);
  assert.equal(dashboard.dayStatus(snapshot, rows), "unknown");
  rows.set(8, { nutrition_complete: null });
  assert.equal(dashboard.dayStatus(snapshot, rows), "complete");
  snapshot.today_meals = [];
  assert.equal(dashboard.dayStatus(snapshot, new Map()), "complete");
  assert.equal(dashboard.shownTotal(snapshot, rows, "calories"), 0);
});

test("ring preserves fractional calories, caps progress and hides ambiguous balances", () => {
  assert.deepEqual(dashboard.calorieBalance(1500.25, 1500, "complete"), { left: -0.25, percent: 100 });
  assert.equal(dashboard.calorieBalance(0, 1500, "complete").left, 1500);
  for (const goal of [0, undefined, -1]) assert.equal(dashboard.calorieBalance(0, goal, "complete"), null);
  for (const status of ["unknown", "partial"]) assert.equal(dashboard.calorieBalance(20, 1200, status), null);
});

test("dashboard preserves the separate food and drink water components", () => {
  assert.deepEqual(dashboard.waterAmounts({ today: { water_g: 121.7, additive_water_g: 150 } }),
    { food: 122, drinks: 150, total: 272 });
});
