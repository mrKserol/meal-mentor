import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { transformWithEsbuild } from "vite";
const source = await readFile(new URL("../src/utils/localMealDrafts.ts", import.meta.url), "utf8");
const {code} = await transformWithEsbuild(source, "localMealDrafts.ts", {format:"esm"});
const { textOperationId, saveLocalMealDraft, loadLocalMealDraft, removeLocalMealDraft, clearLocalMealDrafts } = await import(`data:text/javascript;base64,${Buffer.from(code).toString("base64")}`);
const map = new Map();
Object.defineProperty(globalThis, "localStorage", {configurable:true,value:{
  get length(){return map.size;}, key(i){ return [...map.keys()][i] ?? null; },
  setItem(k,v){map.set(k,String(v));}, getItem(k){return map.get(k) ?? null;}, removeItem(k){map.delete(k);}
}});
const data = {ingredients:{rice:{grams:200,state:"dry",selected_food_id:"mm-pilot-4730"}},nutrition:{calories:730},prediction:"rice",prediction_translated:"Рис",image_base64:"DO NOT STORE IMAGE",image_url:"DO NOT STORE URL"};

test("draft survives a new view but is scoped to account and meal; photo bytes and URL are excluded",()=>{
  map.clear();
  assert.equal(saveLocalMealDraft(1,"edit:123",data,null,1000),true);
  assert.equal(loadLocalMealDraft(2,"edit:123",1001),null);
  assert.equal(loadLocalMealDraft(1,"edit:124",1001),null);
  const draft = loadLocalMealDraft(1,"edit:123",1001);
  assert.deepEqual(draft.data.ingredients,data.ingredients);
  assert.equal(draft.data.nutrition.calories,730);
  assert.equal(draft.data.image_base64,undefined);
  assert.equal(draft.data.image_url,undefined);
  assert.equal([...map.values()].join('').includes("DO NOT STORE"),false);
});

test("expired drafts are discarded; successful save and logout remove only the intended entries",()=>{
  map.clear();
  saveLocalMealDraft(1,"edit:123",data,null,1000);
  assert.equal(loadLocalMealDraft(1,"edit:123",1000+86400001),null);
  assert.equal(map.size,0);
  saveLocalMealDraft(1,"edit:123",data,null,1000);
  saveLocalMealDraft(1,"photo:abc",data,null,1000);
  saveLocalMealDraft(2,"edit:123",data,null,1000);
  removeLocalMealDraft(1,"edit:123");
  assert.equal(loadLocalMealDraft(1,"edit:123",1001),null);
  assert.notEqual(loadLocalMealDraft(1,"photo:abc",1001),null);
  clearLocalMealDrafts(1);
  assert.equal(loadLocalMealDraft(1,"photo:abc",1001),null);
  assert.notEqual(loadLocalMealDraft(2,"edit:123",1001),null);
});

test("restored drafts retain generic sources without personal matches", () => {
  map.clear();
  const possible_allergen_sources = [{category:"sesame",basis:"recipe"}];
  saveLocalMealDraft(1,"text",{...data,possible_allergen_sources,allergen_review:{warnings:["private"]}});
  const stored = loadLocalMealDraft(1,"text").data;
  assert.deepEqual(stored.possible_allergen_sources, possible_allergen_sources);
  assert.equal(stored.allergen_review, undefined);
});

test("draft keeps generic evidence and confidence but no profile or review",()=>{
  map.clear();
  const hints = [{category:"sesame",basis:"ingredient"}];
  saveLocalMealDraft(1,"text",{...data, ingredients:{sesame:{grams:null}},nutrition_complete:false,
    possible_allergen_sources:hints, confidence:0.1,allergen_review:{warnings:[]},allergens:["fish"]});
  const restored = loadLocalMealDraft(1,"text").data;
  assert.equal(restored.ingredients.sesame.grams,null);
  assert.equal(restored.nutrition_complete,false);
  assert.equal(restored.confidence,0.1);
  assert.deepEqual(restored.possible_allergen_sources,hints);
  assert.equal(restored.allergens,undefined);
  assert.equal(restored.allergen_review,undefined);
});

test("the pending text UUID belongs to the draft, even when another tab finishes", () => {
  map.clear();
  const a = {operationId:textOperationId("rice"), input:"rice", history:[]};
  assert.ok(saveLocalMealDraft(1, "text", data, null, Date.now(), a));
  assert.equal(loadLocalMealDraft(2, "text"), null);
  const b = loadLocalMealDraft(1, "text").pendingText;
  assert.equal(b.operationId, a.operationId);
  saveLocalMealDraft(1, "text", data);
  assert.equal(loadLocalMealDraft(1, "text").pendingText, undefined);
  assert.equal(textOperationId("rice", a), b.operationId);
  assert.notEqual(textOperationId("egg", a), a.operationId);
  assert.notEqual(textOperationId("rice"), a.operationId);
  assert.equal(textOperationId("rice", {input:"rice",history:[]}, a.operationId), a.operationId);
  const correction = {operationId:textOperationId("rice"), input:"rice", original:"rice", history:["egg"]};
  saveLocalMealDraft(1, "text", data, null, Date.now(), correction);
  assert.deepEqual(loadLocalMealDraft(1, "text").pendingText, correction);
  assert.notEqual(correction.operationId, a.operationId);
});

test("manual entry cannot overwrite a pending text analysis or its retry identifier", () => {
  map.clear();
  const pending = { operationId: crypto.randomUUID(), input: "рис", history: [] };
  saveLocalMealDraft(1, "text", data, null, 1000, pending);
  saveLocalMealDraft(1, "manual", { ...data, prediction: "water" }, null, 1001);
  assert.equal(loadLocalMealDraft(1, "manual", 1002).data.prediction, "water");
  removeLocalMealDraft(1, "manual");
  assert.deepEqual(loadLocalMealDraft(1, "text", 1003).pendingText, pending);
});
