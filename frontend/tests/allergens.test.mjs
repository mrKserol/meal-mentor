import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";
const code = ts.transpile(readFileSync(new URL("../src/utils/mealFlow.ts", import.meta.url), "utf8"),
  { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 });
const { parseAnalyzeResponse } = await import("data:text/javascript," + encodeURIComponent(code));

test("meal parsing retains warnings separately from food and ignores invalid extras", () => {
  const base = { status:"success", ingredients:{rice:100} };
  const hints = [{category:"sesame",basis:"sauce"}];
  const review = {limited:false,uncertain:true,warnings:[{category:"sesame",label:"Кунжут",level:"possible",source:"соус"}]};
  const meal = parseAnalyzeResponse({...base, possible_allergen_sources:hints,allergen_review:review});
  assert.deepEqual(meal.ingredients,base.ingredients);
  assert.deepEqual(meal.allergen_review,review);
  assert.deepEqual(meal.possible_allergen_sources,hints);
  assert.deepEqual(parseAnalyzeResponse({...base,allergen_review:{warnings:[{}]},possible_allergen_sources:[{}]}),parseAnalyzeResponse(base));
});

test("missing mass stays unknown and only removed or replaced products yield removed names", async () => {
  const { removedIngredients, setIngredientGrams, formatRecognitionQuestion } =
    await import("data:text/javascript," + encodeURIComponent(code));
  const rows = { egg:100, sesame:{grams:null} };
  assert.match(formatRecognitionQuestion(rows), /sesame \(уточните вес\)/);
  assert.deepEqual(removedIngredients(rows, setIngredientGrams(rows,"sesame",5)), []);
  assert.deepEqual(removedIngredients(rows, {egg:100}), ["sesame"]);
  assert.deepEqual(removedIngredients(rows, {egg:100,sesame:{ingredient_name:"rice",grams:40}}), ["sesame"]);
  assert.equal(setIngredientGrams(rows,"egg",null).egg.grams,null);
});
