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
