import { withAIIntent } from "./aiIntent";
import axios from "axios";

import { authClient } from "./authApi";
import type { IngredientEntry, NutritionMatch } from "../utils/mealFlow";

const API_URL = import.meta.env.VITE_API_URL;

if (!API_URL) {
  throw new Error("VITE_API_URL is not defined");
}

type MealAnalyzeContext = {
  photo_draft_id?: string;
  comment?: string | null;
  previous_ingredients?: Record<string, IngredientEntry> | null;
  previous_prediction?: string | null;
  correction?: string | null;
  correction_history?: string[];
};

export async function analyzeMealImageBase64(
  accessToken: string,
  image_base64: string,
  context: MealAnalyzeContext = {},
): Promise<Record<string, unknown>> {
  const { data } = await authClient.post<Record<string, unknown>>(
    "/users/me/meals/analyze",
    { image_base64, ...context },
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
  return data;
}

export async function analyzeMealText(
  accessToken: string,
  operationId: string,
  payload: { text: string } & Omit<MealAnalyzeContext, "comment" | "photo_draft_id">,
): Promise<Record<string, unknown>> {
  const { data } = await authClient.post<Record<string, unknown>>(
    "/users/me/meals/analyze-text",
    { ...payload, operation_id: operationId },
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
  return data;
}

export async function analyzeMealImageWithText(
  accessToken: string,
  image_base64: string,
  text: string,
  previous_ingredients?: Record<string, IngredientEntry> | null,
  previous_prediction?: string | null,
  comment?: string | null,
  correction_history?: string[],
  photo_draft_id?: string,
): Promise<Record<string, unknown>> {
  const { data } = await authClient.post<Record<string, unknown>>(
    "/users/me/meals/analyze-image-text",
    {
      image_base64,
      text,
      previous_ingredients,
      previous_prediction,
      comment,
      correction_history,
      photo_draft_id,
    },
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
  return data;
}

export async function recalculateMealNutrition(
  ingredients: Record<string, IngredientEntry>,
  savedMeal?: { id: number; accessToken: string },
  accessToken?: string,
  possible_allergen_sources?: Array<{category: string; basis: string}>,
  meal_local_datetime?: string,
  meal_observation?: "protein" | "fiber",
  confidence?: number | null,
  removed_ingredients?: string[],
): Promise<Record<string, unknown>> {
  const request = Object.fromEntries(Object.entries(ingredients).map(([name, entry]) => {
    if (typeof entry !== "object" || entry === null) return [name, entry];
    const { nutrition_match, nutrients, ...input } = entry;
    return [name, input];
  }));
  if (savedMeal) {
    const { data } = await authClient.post<Record<string, unknown>>(
      `/users/me/meals/${savedMeal.id}/recalculate`,
      { ingredients: request, possible_allergen_sources, meal_local_datetime, meal_observation, confidence, removed_ingredients },
      { headers: { Authorization: `Bearer ${savedMeal.accessToken}` } },
    );
    return data;
  }
  if (accessToken) {
    const { data } = await authClient.post<Record<string, unknown>>(
      "/users/me/meals/recalculate", { ingredients: request, possible_allergen_sources, meal_local_datetime, meal_observation, confidence, removed_ingredients },
      { headers: { Authorization: `Bearer ${accessToken}` } },
    );
    return data;
  }
  const { data } = await axios.post<Record<string, unknown>>(`${API_URL}/meals/recalculate`, {
    ingredients: request,
  });
  return data;
}

export type NutritionProductOption = {
  food_id: string;
  name: string;
  name_ru: string;
  name_en: string;
  state: string;
  source_state: string;
  status: "exact" | "estimated";
  estimate_basis: string | null;
  reason: string | null;
  calories_per_100g: number | null;
  source?: string;
  macros?: PersonalFoodMacros;
};

export type FoodNameResolveResult = {
  status: string;
  input_name: string;
  canonical_name: string | null;
  display_name: string | null;
  language: string | null;
  default_state: string | null;
  category: string | null;
  source: string | null;
  confidence: number | null;
  options?: NutritionProductOption[] | null;
  nutrition_match?: NutritionMatch | null;
  error?: string;
};

export async function resolveIngredientName(
  accessToken: string,
  payload: { name: string; grams?: number; state?: string | null; current_food_id?: string },
): Promise<FoodNameResolveResult> {
  const { data } = await authClient.post<FoodNameResolveResult>(
    "/users/me/ingredients/resolve",
    payload,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
  return data;
}

export type MealSavePayload = {
  ingredients: Record<string, IngredientEntry>;
  source_type: string;
  telegram_file_id?: string | null;
  prediction?: string | null;
  prediction_translated?: string | null;
  prediction_language?: string | null;
  user_text?: string | null;
  image_base64?: string | null;
  meal_local_date?: string | null;
  /** Local wall time: YYYY-MM-DDTHH:mm */
  meal_local_datetime?: string | null;
} & (
  | { save_operation_id: string; photo_draft_id?: never }
  | { photo_draft_id: string; save_operation_id?: never }
);

export async function saveMyMealToDiary(
  accessToken: string,
  payload: MealSavePayload,
): Promise<void> {
  await authClient.post("/users/me/meals/save", payload, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export type PersonalFoodMacros = { calories: number; proteins: number; fats: number; carbohydrates: number };

export async function estimatePersonalFood(accessToken: string, name: string) {
  return withAIIntent(accessToken, "estimate", name, async (id) => {
    const { data } = await authClient.post<{ macros: PersonalFoodMacros; estimate_token: string }>(
      "/users/me/ingredients/estimate", { name }, { headers: { "Idempotency-Key": id, Authorization: `Bearer ${accessToken}` } },
    );
    return data;
  });
}

export async function createPersonalFood(accessToken: string, name: string, macros: PersonalFoodMacros, estimateToken?: string) {
  const { data } = await authClient.post<NutritionProductOption>(
    "/users/me/ingredients/personal", { name, ...macros, estimate_token: estimateToken },
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
  return data;
}
