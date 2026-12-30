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
  define: { "import.meta.env.VITE_API_URL": JSON.stringify("http://127.0.0.1:1") },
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

test("water recording dialog shows both sources, quick amounts and an editable amount", async () => {
  const { WaterCard } = await server.ssrLoadModule("/src/components/dashboard/WaterCard.tsx");
  const { AuthContext } = await server.ssrLoadModule("/src/context/AuthContext.tsx");
  const html = renderToStaticMarkup(h(AuthContext.Provider, { value: {} }, h(WaterCard, {
    amounts: { total: 1017, food: 417, drinks: 600 }, open: true,
    onOpen() {}, onClose() {}, onSaved() {},
  })));
  const dialog = html.slice(html.indexOf("<dialog"));
  assert.match(dialog, /Выпито отдельно.*600 мл/);
  assert.match(dialog, /Из еды.*417 мл/);
  assert.match(dialog, /<input[^>]*aria-label="Объём воды, мл"[^>]*>/);
  for (const amount of [100, 200, 250]) {
    assert.match(dialog, new RegExp(`<button[^>]*>${amount} мл</button>`));
  }
});

const flow = await server.ssrLoadModule("/src/utils/mealFlow.ts");
const { MealCompositionForm } = await server.ssrLoadModule("/src/components/meals/MealCompositionForm.tsx");
const { MealTotals } = await server.ssrLoadModule("/src/components/meals/MealTotals.tsx");
const { NutritionDiaryCard } = await server.ssrLoadModule("/src/components/dashboard/NutritionDiaryCard.tsx");
const { RecentMealsCard } = await server.ssrLoadModule("/src/components/dashboard/RecentMealsCard.tsx");
const { StaticRouter } = await import("react-router-dom/server.js");

test("unavailable day details cannot confirm a zero or an exact calorie balance", () => {
  const snapshot = { today: { calories: 0, fat_g: 0 }, today_meals: [{ id: 8 }] };
  const rows = new Map();
  const status = dashboard.dayStatus(snapshot, rows);
  assert.equal(dashboard.shownTotal(snapshot, rows, "calories"), null);
  const html = renderToStaticMarkup(h(StaticRouter, { location: "/dashboard" },
    h(NutritionDiaryCard, { snapshot, rows, target: { target_calories: 1900 }, status }),
    h(RecentMealsCard, { rows, items: [{ id: "8", calories: 0, fat_g: 0, predictionLine: "Вода" }] })));
  assert.match(html, /Полноту расчёта проверить не удалось/);
  assert.match(html, /<strong[^>]*>–<\/strong>/);
  assert.match(html, /<b>–<\/b>/);
  assert.doesNotMatch(html, /Осталось|Сверх цели/);
  snapshot.today.calories = 12.375;
  assert.equal(dashboard.shownTotal(snapshot, rows, "calories"), 12.375);
  snapshot.today.calories = 0;
  rows.set(8, { nutrition_complete: true, items: [{ calories: 0 }] });
  assert.equal(dashboard.shownTotal(snapshot, rows, "calories"), 0);
});

test("editor preserves precision and catalog metadata through a weight change and in-place replacement", () => {
  const per_100g = Object.fromEntries(Array.from({ length: 74 }, (_, i) =>
    [i === 0 ? "calories" : "field" + i, i === 3 ? null : "100.375000012"]));
  const entry = {
    grams: 100, state: "baked", nutrition_receipt: "fixture-receipt", nutrition_context: "prepared_dish",
    nutrition_match: { food_id: "fixture-1", status: "estimated", source: "nutrition_v4.csv", per_100g },
    nutrients: { calories: { value: 100.375000012, unit: "kcal" } },
  };
  const raw = { status: "success", ingredients: { water: 50, rice: entry, salt: 1 },
    nutrition_complete: true, nutrition: { calories: 100.375000012, proteins: 2, fats: 0, carbohydrates: 20 } };
  const initial = structuredClone(raw);
  const meal = flow.parseAnalyzeResponse(raw);
  const html = render(MealCompositionForm, { mealData: meal, primaryLabel: "Записать" });
  assert.match(html, /100 ккал/);
  assert.match(html, /Уточнить, rice/);
  assert.match(html, /Расчёт приблизительный/);
  const changed = flow.setIngredientGrams(meal.ingredients, "rice", 143.725);
  assert.deepEqual(changed.rice, { ...initial.ingredients.rice, grams: 143.725 });
  assert.deepEqual(Object.keys(flow.replaceIngredientInPlace(changed, "rice", "bean", entry)), ["water", "bean", "salt"]);
  assert.deepEqual(raw, initial);
});

test("the composition marks unknown weight and never counts stale calories as a known zero", () => {
  const water = { grams: 200, nutrients: { calories: { value: 0 } } };
  const meal = { ingredients: { water }, nutrition: { calories: 0, proteins: 0, fats: 0, carbohydrates: 0 } };
  assert.match(render(MealTotals, { meal }), /0 ккал/);
  const unknown = { ...water, grams: null };
  const html = render(MealCompositionForm, { mealData: { ...meal, ingredients: { unknown } } });
  assert.match(html, /Уточните вес/);
  assert.match(html, /Калории не рассчитаны/);
  assert.doesNotMatch(html, /0 ккал/);
  const partial = { ...meal, nutrition_complete: false, ingredients: { water, unknown } };
  assert.match(render(MealTotals, { meal: partial }), /Учтено: 0 ккал/);
  assert.match(render(MealTotals, { meal: partial }), /Итог блюда неполный/);
});

const journal = await server.ssrLoadModule("/src/components/diary/MealHistoryDaySection.tsx");
const stats = await server.ssrLoadModule("/src/components/diary/DiaryStatsCard.tsx");
const { quantity, ANALYSIS_GROUPS, nutrientProfilePeriodTitle } = await server.ssrLoadModule("/src/components/diary/diaryStatsUtils.ts");
const { WeightHistoryCard } = await server.ssrLoadModule("/src/components/diary/WeightHistoryCard.tsx");
const { zeroDayNutritionTotals } = await server.ssrLoadModule("/src/types/mealsDay.ts");

test("diary date strip stops at the oldest recorded week and marks zero-calorie entries", async () => {
  const { AuthContext } = await server.ssrLoadModule("/src/context/AuthContext.tsx");
  const { diaryDateRange } = await server.ssrLoadModule("/src/components/diary/diaryDates.ts");
  const renderHistory = (recordedDays) => renderToStaticMarkup(h(AuthContext.Provider, { value: { user: null } }, h(journal.MealHistoryDaySection, {
    today: "2026-12-30", accessToken: "fixture", nutritionTarget: null,
    recordedDays,
    activityDays: [{ date: "2026-12-21", calories: 500 }],
  })));
  const html = renderHistory(["2026-12-21", "2026-12-22"]);
  assert.match(html, /aria-label="Лента дат дневника"/);
  assert.match(html, /data-day="2026-12-17"/);
  assert.doesNotMatch(html, /data-day="2026-12-16"/);
  assert.match(html, /data-day="2026-12-22"[^>]+есть данные/);
  assert.match(html, /data-day="2026-12-30"/);
  assert.match(html, /data-day="2026-12-31"/);
  assert.doesNotMatch(html, /Точки — дни с данными в сводке/);
  assert.match(html, /aria-label="Дата дневника"/);
  const empty = renderHistory([]);
  assert.match(empty, /data-day="2026-12-24"/);
  assert.doesNotMatch(empty, /data-day="2026-12-23"/);
  assert.equal(diaryDateRange("2026-12-30", "2026-06-11", undefined)[0], "2026-06-11");
  assert.equal(diaryDateRange("2026-12-30", "2026-12-30", "2026-06-11").includes("2026-06-11"), true);
});

test("diary preserves historical targets, partial totals and measured zero", () => {
  const unknown = { calories: 0, items: [{ calories: null }], nutrition_complete: false };
  const water = { calories: 0, items: [{ calories: 0 }], nutrition_complete: true };
  const goals = (rows, target = null) => journal.buildDayGoals(target, rows, zeroDayNutritionTotals())[0];
  assert.equal(goals([unknown]).value, null);
  assert.equal(goals([water]).value, 0);
  assert.equal(goals([]).value, null);
  assert.equal(goals([water]).target, null);
  const known = { ...water, calories: 862.625 };
  assert.equal(goals([known, unknown], { target_calories: 1725 }).percent, 50);
  assert.equal(goals([known]).value, 862.625);
  assert.equal(journal.mealValue(unknown, "water_g"), null);
});

test("period statistics show selectable averages and labeled weekly chart without the redundant list", () => {
  const week = { days: Array.from({length: 7}, (_, i) => ({date: "2026-02-0" + (i+1), calories: i === 0 ? 1234 : 0, bar_percent: i === 0 ? 100 : 0, nutrients: i === 0 ? { calories: 1234, fiber_g: 4.5 } : {}})),
    days_with_data: 2, avg_calories: 913.625, avg_salt_g: 0.07 };
  const output = render(stats.DiaryStatsCard, { snapshot: { week } });
  assert.match(output, /914 ккал/);
  assert.doesNotMatch(output, /Для среднего учтены|>Калории по дням</);
  assert.doesNotMatch(output, /Среднее за день/);
  assert.match(output, /aria-pressed="true"[^>]*>[^<]*<span>Калории/);
  assert.match(output, /aria-pressed="false"[^>]*>[^<]*<span>Клетчатка/);
  assert.match(output, /1234/);
  assert.match(output, /0,07 г/);
  assert.equal(quantity(null, "мг"), "–");
  assert.equal(quantity(0, "мг"), "0 мг");
  assert.equal(ANALYSIS_GROUPS.length, 7);
  const displayedNutrients = ANALYSIS_GROUPS.flatMap(g => g.items);
  assert.ok(!displayedNutrients.some(item => item.key === "fatty_acids_total_trans_mg"), "Unreliable trans-fat data must not be listed");
  assert.ok(displayedNutrients.some(item => item.key === "cholesterol_mg"));
  assert.equal(displayedNutrients.length, 68);
  assert.ok(!displayedNutrients.some(item => ["serving_size_g", "ash_g"].includes(item.key)));
  assert.equal(nutrientProfilePeriodTitle("week"), "Ориентировочная оценка содержания питательных веществ за неделю (в среднем за сутки)");
  assert.equal(nutrientProfilePeriodTitle("month"), "Ориентировочная оценка содержания питательных веществ за месяц (в среднем за сутки)");
});

test("weight history keeps every point and note while chart labels are sparse", () => {
  const items = Array.from({length: 14}, (_, id) => ({ id, weight_kg: 72.5, notes: "Запись " + id, measured_at: "2026-02-01T10:00:00Z" }));
  const html = render(WeightHistoryCard, { items, phase: "ready", period: "all", weightKg: 72.5, readonly: true });
  assert.equal(html.match(/<time /g)?.length, 14);
  assert.match(html, /Запись 13/);
  assert.doesNotMatch(html, /NaN|Добавить взвешивание/);
});

test("weight tab uses one compact card with recent measurements in reverse order and no empty periods", () => {
  const items = [
    {id: 1, weight_kg: 71.1, measured_at: "2026-12-01T10:00:00Z"},
    {id: 2, weight_kg: 70, measured_at: "2026-12-27T10:00:00Z", notes: "Утром"},
  ];
  const html = render(WeightHistoryCard, { weightKg: 70, items, phase: "ready", onAddWeight() {} });
  assert.doesNotMatch(html, /Период взвешиваний|1 мес|3 мес|6 мес|История веса|Текущий вес/);
  assert.equal(html.match(/class="mm-panel/g)?.length, 1);
  assert.match(html, /<polyline/);
  assert.equal(html.match(/<time /g)?.length, 2);
  assert.ok(html.indexOf('2026-12-27') < html.lastIndexOf('2026-12-01'));
  assert.match(html, /Утром/);
  const legacyNotes = render(WeightHistoryCard, {weightKg: 70, phase: "ready", items: [{...items[0], notes:"weight at check-in"}, {...items[1], notes:"Моя заметка"}]});
  assert.match(legacyNotes, /Начальное взвешивание/);
  assert.match(legacyNotes, /Моя заметка/);
  assert.doesNotMatch(legacyNotes, /weight at check-in/);
  assert.match(html, /Добавить взвешивание/);
  const empty = render(WeightHistoryCard, {weightKg: null, items: [], phase: "ready", onAddWeight() {}});
  assert.match(empty, /Пока нет взвешиваний/);
  assert.doesNotMatch(empty, /<svg[^>]*aria-label="График изменения веса"|Период взвешиваний/);
  const single = render(WeightHistoryCard, {weightKg: 70, items: [items[1]], phase: "ready"});
  assert.match(single, /<circle/);
  assert.doesNotMatch(single, /<polyline/);
});

test("reopening a saved dish keeps ordered catalog and personal items with complete nutrient maps", () => {
  const nutrients = Object.fromEntries(Array.from({ length: 74 }, (_, i) => ["field" + i, {value: i ? i / 37 : null, unit: "g"}]));
  const items = ["catalog:rice","personal:abc"].map((food_id, id) => ({ id: id+1, item_name: "рис",
    ingredient_state: id ? "dry" : "cooked", estimated_weight_g: 120, nutrients,
    nutrition_match: {food_id, status: "exact", source: id ? "personal_manual" : "nutrition_v4.csv"} }));
  const data = flow.webMealRowToComposition({ items, id: 8, prediction: "Рис", calories: 100.125 });
  const result = Object.values(flow.setIngredientGrams(data.ingredients, "рис", 163));
  assert.deepEqual(result.map(r => r.meal_item_id), [1,2]);
  assert.deepEqual(result.map(r => r.state), ["cooked","dry"]);
  assert.deepEqual(result.map(r => r.nutrition_match), items.map(r => r.nutrition_match));
  assert.deepEqual(result.map(r => r.nutrients), [nutrients, nutrients]);
});

test("additives preserve zero, decimal precision and absent values", async () => {
  const { nutrientInputs, nutrientValues } = await server.ssrLoadModule("/src/components/additives/additiveValues.ts");
  const values = { iron_mg: 0, vitamin_c_mg: 31.125, protein_g: 0.00015 };
  const input = nutrientInputs({ ...values, unknown: null });
  assert.deepEqual(nutrientValues({...input, empty: ""}), values);
  assert.deepEqual(nutrientValues({iron_mg: "0,025"}), {iron_mg: 0.025});
  for (const raw of ["-1", "3mg", "Infinity"]) assert.throws(() => nutrientValues({iron_mg: raw}));
});

test("supplement editor and read-only view keep units and hide unreliable trans fats", async () => {
  const { AdditiveNutrientsForm } = await server.ssrLoadModule("/src/components/additives/AdditiveNutrientsForm.tsx");
  for (const readOnly of [true, false]) {
    const markup = render(AdditiveNutrientsForm, {readOnly, onChange() {},
      nutrients: {fatty_acids_total_trans_mg:"18", iron_mg:"0"},
      nutrientFields: [{key:"iron_mg",label:"Железо",unit:"мг"},
        {key:"fatty_acids_total_trans_mg",label:"Трансжиры",unit:"мг"}]});
    assert.doesNotMatch(markup, /Трансжиры/);
    assert.match(markup, /Железо/);
    assert.match(markup, /мг/);
    if (readOnly) assert.doesNotMatch(markup, /<button/);
    else assert.match(markup, /value="0"/);
  }
});

test("curator roster filters only the supplied clients and tolerates missing names", async () => {
  const {filterClients} = await server.ssrLoadModule("/src/components/curator/Roster.tsx");
  const people = [{id: 4, first_name: "Алёна"}, {id: 5, first_name: null}];
  assert.deepEqual(filterClients(people, " АЛЕН "), [people[0]]);
  assert.deepEqual(filterClients(people, "ID 5"), [people[1]]);
  assert.deepEqual(filterClients(people, "Нет такого"), []);
  assert.equal(people.length, 2);
});

test("curator profile distinguishes a zero target from missing data", async () => {
  const {CuratorUserProfileSummary} = await server.ssrLoadModule("/src/components/curator/CuratorUserProfileSummary.tsx");
  const profile = {birth_date: null, target_weight_kg: null, height_cm: 172};
  const empty = render(CuratorUserProfileSummary, {profile, target: null});
  assert.doesNotMatch(empty, /0 ккал|<input|<button/);
  assert.match(empty, /172 см/);
  assert.match(render(CuratorUserProfileSummary, {profile, target: {target_calories: 0}}), /0 ккал/);
});

test("read-only journal does not expose weight changes even with an action supplied", async () => {
  const { WeightHistoryCard } = await server.ssrLoadModule("/src/components/diary/WeightHistoryCard.tsx");
  const props = {weightKg: 73, period: "3m", items: [], phase: "ready", onAddWeight() {}};
  assert.match(render(WeightHistoryCard, props), /Добавить взвешивание/);
  assert.doesNotMatch(render(WeightHistoryCard, {...props, readonly: true}), /Добавить взвешивание/);
});

const adminValues = await server.ssrLoadModule("/src/components/admin/values.ts");

test("D7 filters loaded accounts without mutating server order or conflating rights", () => {
  const users = [
    { id: 42, first_name: "Анна", role: "admin", curator_enabled: true, provider: "email" },
    { id: 3, username: "help", provider: "telegram", telegram_id: 178 },
  ];
  const by = (q, order) => adminValues.filterUsers(users, q, order).map((u) => u.id);
  assert.deepEqual(by(" АНН "), [42]);
  assert.deepEqual(by("178"), [3]);
  assert.deepEqual(by("TELEGRAM"), [3]);
  assert.deepEqual(by("", "id"), [3, 42]);
  assert.deepEqual(by(""), [42, 3]);
});

test("D7 distinguishes missing, zero, false and explicit overrides of Premium defaults", () => {
  const { featureValue, included, display } = adminValues;
  assert.equal(featureValue({ value_type: "limit", value_int: 0 }), "0");
  assert.equal(featureValue({ value_type: "boolean", value_bool: false }), "Нет");
  assert.equal(featureValue({ value_type: "limit", value_int: null }), "Не задано");
  assert.equal(display(null), "Не задано");
  const plan = {
    code: "premium",
    features: [{ feature_key: "ai_chat_enabled", value_type: "boolean", value_bool: false }],
  };
  assert.equal(included(plan, "ai_chat"), false);
  assert.equal(included(plan, "additives"), true);
  assert.equal(included(plan, "curator"), false);
  assert.equal(included({ ...plan, code: "standard" }, "additives"), false);
});

test("D7 subscription retry sends the original operation and confirmation", async () => {
  const { authClient } = await server.ssrLoadModule("/src/api/authApi.ts");
  const { changeBase, cancelSubscription, grantSubscription } =
    await server.ssrLoadModule("/src/api/adminApi.ts");
  const original = authClient.post;
  const calls = [];
  try {
    authClient.post = async (path, body) => {
      calls.push([path, body]);
      return { data: {} };
    };
    const id = "39b8621f-bb2c-4da3-aa76-bb44b98a6802";
    for (let i = 0; i < 2; i++) await changeBase("local", 8, "extend", { days: 9 }, id);
    assert.deepEqual(calls[0], [
      "/admin/subscriptions/8/extend",
      { days: 9, confirmed: true, operation_id: id },
    ]);
    assert.deepEqual(calls[1], calls[0]);
    await cancelSubscription("local", 8, id);
    assert.deepEqual(calls[2], ["/admin/subscriptions/8/cancel", { confirmed: true, operation_id: id }]);
    await grantSubscription("local", 4, { plan_id: 2 }, id);
    assert.deepEqual(calls[3], ["/admin/users/4/grant-subscription", { plan_id: 2, operation_id: id }]);
  } finally {
    authClient.post = original;
  }
});


test("PWA name is consistently MealMentor", () => {
  const manifest = JSON.parse(readFileSync(new URL("../public/manifest.webmanifest", import.meta.url), "utf8"));
  const index = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  assert.equal(manifest.name, "MealMentor");
  assert.equal(manifest.short_name, "MealMentor");
  assert.match(index, /<title>MealMentor<\/title>/);
  assert.match(index, /apple-mobile-web-app-title" content="MealMentor"/);
});
