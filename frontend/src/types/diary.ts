export interface DiaryRecentMeal {
  id: number;
  title: string;
  meal_type: string | null;
  meal_type_label: string;
  time_local: string;
  calories: number;
  protein_g?: number;
  fat_g?: number;
  carbs_g?: number;
  fiber_g?: number;
  sugar_g?: number;
  sodium_mg?: number;
  saturated_fat_g?: number;
  water_g?: number;
  recorded_at: string;
  prediction?: string | null;
  prediction_translated?: string | null;
  user_text?: string | null;
  composition?: string;
  meal_photo_large?: string | null;
  meal_photo_thumb?: string | null;
  meal_photo_large_url?: string | null;
  meal_photo_thumb_url?: string | null;
}

export interface DiaryWeekDay {
  date: string;
  weekday_short: string;
  calories: number;
  bar_percent: number;
  nutrients?: Record<string, number>;
}

export interface DiaryWeekBlock {
  days: DiaryWeekDay[];
  avg_calories: number;
  avg_protein_g: number;
  avg_fat_g: number;
  avg_carbs_g: number;
  avg_fiber_g: number;
  avg_sugar_g: number;
  avg_salt_g: number;
  avg_saturated_fat_g: number;
  detailed_avg: Record<string, number>;
  detailed_avg_meals?: Record<string, number>;
  detailed_avg_additives?: Record<string, number>;
  days_with_data: number;
}

export interface DiaryTodayTotals {
  calories: number;
  protein_g: number;
  fat_g: number;
  carbs_g: number;
  fiber_g: number;
  water_g?: number;
  additive_water_g?: number;
}

export interface DiaryWeightCard {
  weight_kg: number | null;
  delta_week_kg: number | null;
}

export interface DiaryPeriodDay {
  date: string;
  label: string;
  calories: number;
  bar_percent: number;
  nutrients?: Record<string, number>;
}

export interface DiaryPeriodBlock {
  days: DiaryPeriodDay[];
  avg_calories: number;
  avg_protein_g: number;
  avg_fat_g: number;
  avg_carbs_g: number;
  avg_fiber_g: number;
  avg_sugar_g: number;
  avg_salt_g: number;
  avg_saturated_fat_g: number;
  detailed_avg: Record<string, number>;
  detailed_avg_meals?: Record<string, number>;
  detailed_avg_additives?: Record<string, number>;
  days_with_data: number;
}

export interface DiarySnapshot {
  recorded_days?: string[];
  today_meals: DiaryRecentMeal[];
  week: DiaryWeekBlock;
  month: DiaryPeriodBlock;
  today: DiaryTodayTotals;
  weight: DiaryWeightCard;
}

export type WeightMeasurementPeriod = "1m" | "3m" | "6m" | "1y" | "all";

export interface WeightMeasurementPoint {
  id: number;
  measured_at: string;
  weight_kg: number;
  waist_cm?: number | null;
  body_fat_percent?: number | null;
  notes?: string | null;
}

export interface WeightMeasurementsResponse {
  period: WeightMeasurementPeriod;
  items: WeightMeasurementPoint[];
}

export interface CreateWeightMeasurementPayload {
  weight_kg: number;
  waist_cm?: number;
  body_fat_percent?: number;
  notes?: string;
}
