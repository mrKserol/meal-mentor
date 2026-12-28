import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer, transformWithEsbuild } from "vite";

const source = await readFile(new URL("../src/utils/mealFlow.ts", import.meta.url), "utf8");
const { code } = await transformWithEsbuild(source, "mealFlow.ts", { format: "esm" });
const { knownIngredientCalories, formatMealNutrient, formatMealCalories, formatMealAnalyzedDetail, parseAnalyzeResponse, setIngredientGrams, webMealRowToComposition, replaceIngredientInPlace } =
  await import(`data:text/javascript;base64,${Buffer.from(code).toString("base64")}`);

const riceMatch = {
  status: "estimated",
  food_id: "mm-pilot-6636",
  group_id: null,
  reason: "Типовой профиль",
  candidates: [],
  input_context: "prepared_dish",
};

test("preview and weight edits preserve the v4 match and nutrition context", () => {
  const match = {
    grams: 100,
    state: "cooked",
    nutrition_match: riceMatch,
    nutrition_context: "prepared_dish",
    nutrition_receipt: "verified-draft",
    selected_food_id: "mm-pilot-6636",
  };
  const parsed = parseAnalyzeResponse({
    status: "success",
    ingredients: { rice: match },
    nutrition_complete: false,
    nutrition: { calories: null, proteins: null, fats: null, carbohydrates: null },
  });
  assert.equal(parsed.nutrition.calories, null);
  assert.equal(parsed.nutrition_complete, false);
  assert.deepEqual(setIngredientGrams(parsed.ingredients, "rice", 150).rice, { ...match, grams: 150 });
});

test("reopening an incomplete meal preserves the estimate, null and water zero", () => {
  const composition = webMealRowToComposition({
    items: [
      { item_name: "rice", estimated_weight_g: 200, ingredient_state: "cooked", nutrition_match: riceMatch },
      { item_name: "unknown", estimated_weight_g: 20,
        nutrition_match: { status: "unresolved", food_id: null, candidates: [] },
        nutrients: { calories: { value: null, unit: "kcal" } } },
      { item_name: "water", estimated_weight_g: 200, nutrients: { calories: { value: 0, unit: "kcal" } } },
    ],
    calories: 260,
    nutrition_complete: false,
  });
  assert.equal(composition.nutrition.calories, null);
  assert.equal(composition.ingredients.rice.nutrition_context, "prepared_dish");
  assert.deepEqual(composition.ingredients.rice.nutrition_match, riceMatch);
  assert.equal(composition.ingredients.unknown.nutrition_match.status, "unresolved");
  assert.equal(formatMealNutrient(composition.ingredients.unknown.nutrients.calories.value), "–");
  assert.equal(formatMealNutrient(composition.ingredients.water.nutrients.calories.value), "0");
});

test("reopening keeps two saved profiles even if their historical keys are identical", () => {
  const composition = webMealRowToComposition({
    items: [
      { id: 21, item_name: "rice", estimated_weight_g: 200, ingredient_state: "cooked", nutrition_match: riceMatch },
      { id: 22, item_name: "rice", estimated_weight_g: 100, ingredient_state: "dry",
        nutrition_match: { ...riceMatch, food_id: "mm-pilot-4730" } },
    ],
    calories: 625,
  });
  const rows = Object.values(composition.ingredients);
  assert.deepEqual(rows.map((row) => [row.meal_item_id, row.state, row.nutrition_match.food_id]), [
    [21, "cooked", "mm-pilot-6636"], [22, "dry", "mm-pilot-4730"],
  ]);
  assert.equal(rows[1].ingredient_name, "rice");
});

test("the composition form displays an estimate, unknown data and a real zero", async () => {
  const vite = await createServer({
    configFile: false,
    define: { "import.meta.env.VITE_API_URL": JSON.stringify("http://127.0.0.1:1") },
    esbuild: { jsx: "automatic" },
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true, ws: false, watch: null },
  });
  try {
    const { MealCompositionForm } = await vite.ssrLoadModule("/src/components/meals/MealCompositionForm.tsx");
    const html = renderToStaticMarkup(createElement(MealCompositionForm, {
      mealData: {
        ingredients: {
          rice: { grams: 100, nutrition_match: riceMatch, nutrients: { calories: { value: 130, unit: "kcal" } } },
          zucchini: { grams: 100, nutrition_match: {
            ...riceMatch, display_name_ru: "Кабачок запечённый", estimate_basis_ru: "оценка по варёному",
          } },
          unknown: { grams: 20, nutrition_match: { status: "unresolved", food_id: null, candidates: [] },
            nutrients: { calories: { value: null, unit: "kcal" } } },
          water: { grams: 200, nutrients: { calories: { value: 0, unit: "kcal" } } },
          feta: { grams: 20, nutrients: { calories: { value: 52.8, unit: "kcal" } } },
        },
        nutrition_complete: false,
      },
      primaryLabel: "Сохранить",
      secondaryLabel: "Отмена",
    }));
    assert.match(html, />Изменить<\/button>/);
    assert.doesNotMatch(html, />Выбрать продукт</);
    assert.match(html, /aria-label="Уточнить, Кабачок запечённый"/);
    assert.doesNotMatch(html, />оценка по варёному</);
    assert.match(html, />Уточнить<\/button>/);
    assert.doesNotMatch(html, />Оценка<\/button>/);
    assert.match(html, /Кабачок запечённый/);
    assert.match(html, /оценка по варёному/);
    assert.doesNotMatch(html, /Состояние продукта/);
    assert.match(html, /Нет данных/);
    assert.match(html, />0 ккал</);
    assert.match(html, />53 ккал</);
    assert.doesNotMatch(html, />52,8 ккал</);
    assert.match(html, /Итог блюда неполный/);
    assert.match(html, /Учтено: 183 ккал/);
    assert.match(html, /Не учтено ингредиентов: 2/);
  } finally {
    await vite.close();
  }
});


test("replacing an ingredient retains its own slot and row identity, including first and middle rows", () => {
  const ingredients = { chicken: { grams: 160, meal_item_id: 21, state: "cooked" }, rice: { grams: 200, meal_item_id: 22, state: "cooked" }, zucchini: { grams: 100, meal_item_id: 23, state: "baked" } };
  const chicken = replaceIngredientInPlace(ingredients, "chicken", "fried chicken", { grams: 160, state: "fried", selected_food_id: "mm-food-5394", rematch: true });
  assert.deepEqual(Object.keys(chicken), ["fried chicken", "rice", "zucchini"]);
  assert.equal(chicken["fried chicken"].meal_item_id, 21);
  assert.equal(chicken["fried chicken"].grams, 160);
  const dry = replaceIngredientInPlace(chicken, "rice", "dry rice", { grams: 200, state: "dry", selected_food_id: "mm-pilot-4730", rematch: true });
  assert.deepEqual(Object.keys(dry), ["fried chicken", "dry rice", "zucchini"]);
  assert.equal(dry["dry rice"].meal_item_id, 22);
  assert.deepEqual(Object.keys(ingredients), ["chicken", "rice", "zucchini"]);
  assert.equal(replaceIngredientInPlace(dry, "dry rice", "zucchini", {grams: 200}), null);
  assert.equal(replaceIngredientInPlace(dry, "unknown row", "new", {grams: 200}), null);
  assert.deepEqual(Object.keys(replaceIngredientInPlace(dry, null, "salt", {grams: 2})), ["fried chicken", "dry rice", "zucchini", "salt"]);
});

test("calories round only for display and unknown is not a real zero", () => {
  assert.equal(formatMealCalories(52.8), "53");
  assert.equal(formatMealCalories(8.75), "9");
  assert.equal(formatMealCalories(0), "0");
  assert.equal(formatMealCalories(null), "–");
  assert.equal(formatMealNutrient(52.8), "52,8");
  const nutrition = {calories: 61.55, proteins: 3.25, fats: 4.7, carbohydrates: 2.45};
  assert.match(formatMealAnalyzedDetail({}, nutrition), /Калории: 62 ккал/);
  assert.equal(nutrition.calories, 61.55);
});


test("partial totals do not imply zero when every ingredient is unknown", () => {
  const unknown = { grams: 20, nutrients: { calories: { value: null, unit: "kcal" } } };
  const water = { grams: 100, nutrients: { calories: { value: 0, unit: "kcal" } } };
  assert.deepEqual(knownIngredientCalories({ unknown }), { calories: null, missing: 1 });
  assert.deepEqual(knownIngredientCalories({ unknown, water }), { calories: 0, missing: 1 });
});

test("advice stays separate from nutrition and is rejected for another local day", async () => {
  const { parseMealAdvice } = await import('data:text/javascript;base64,' + Buffer.from(code).toString("base64"));
  const advice = { local_date:"2024-03-10", code:"remaining", text:"Останется около 400 ккал." };
  assert.deepEqual(parseMealAdvice(advice,"2024-03-10T23:59"),advice);
  assert.equal(parseMealAdvice(advice,"2024-03-11T00:00"),null);
  assert.equal(parseMealAdvice({...advice,text:42}),null);
  assert.equal(parseMealAdvice(undefined),null);
  assert.equal(parseAnalyzeResponse({status:"success",meal_observation:"protein"}).meal_observation,"protein");
  assert.equal(parseAnalyzeResponse({status:"success",meal_observation:"unknown"}).meal_observation,undefined);
});
