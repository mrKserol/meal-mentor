import { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Dialog } from "../components/ui/Dialog";

import { getMyNutritionTarget } from "../api/authApi";
import { addMyWeightMeasurement, getMyDiary, getMyWeightMeasurements } from "../api/diaryApi";
import { DiaryStatsCard } from "../components/diary/DiaryStatsCard";
import { MealHistoryDaySection } from "../components/diary/MealHistoryDaySection";
import { WeightHistoryCard } from "../components/diary/WeightHistoryCard";
import { AppShell } from "../components/layout/AppShell";
import { useAuth } from "../hooks/useAuth";
import type { DiarySnapshot, WeightMeasurementPeriod, WeightMeasurementPoint } from "../types/diary";
import type { NutritionTarget } from "../types/auth";

const MEAL_MENTOR_ACCESS_TOKEN_KEY = "meal_mentor_access_token";

export function DiaryPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { user, validateSession, logout, getAccessToken } = useAuth();
  const [tab, setTab] = useState("Записи");
  const weightRequest = useRef(0);
  const [snapshot, setSnapshot] = useState<DiarySnapshot | null>(null);
  const [nutritionTarget, setNutritionTarget] = useState<NutritionTarget | null>(null);
  const [diaryPhase, setDiaryPhase] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [diaryError, setDiaryError] = useState<string | null>(null);
  const [weightPeriod, setWeightPeriod] = useState<WeightMeasurementPeriod>("3m");
  const [weightMeasurements, setWeightMeasurements] = useState<WeightMeasurementPoint[]>([]);
  const [weightPhase, setWeightPhase] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [weightError, setWeightError] = useState<string | null>(null);
  const [weightModalOpen, setWeightModalOpen] = useState(false);
  const [newWeightKg, setNewWeightKg] = useState("");
  const [newWeightNotes, setNewWeightNotes] = useState("");
  const [weightSaving, setWeightSaving] = useState(false);
  const [weightSaveError, setWeightSaveError] = useState<string | null>(null);
  const [mealHistoryRefresh, setMealHistoryRefresh] = useState(0);

  const loadDiary = useCallback(async () => {
    setDiaryPhase("loading");
    setDiaryError(null);
    try {
      const ok = await validateSession();
      if (!ok) {
        navigate("/login", { replace: true });
        return;
      }
      const token = getAccessToken() ?? localStorage.getItem(MEAL_MENTOR_ACCESS_TOKEN_KEY);
      if (!token) {
        navigate("/login", { replace: true });
        return;
      }
      const [snap, ntEnv] = await Promise.all([getMyDiary(token), getMyNutritionTarget(token)]);
      setSnapshot(snap);
      setNutritionTarget(ntEnv.nutrition_target);
      setDiaryPhase("ready");
    } catch (e) {
      if (axios.isAxiosError(e) && e.response?.status === 401) {
        navigate("/login", { replace: true });
        return;
      }
      const message =
        axios.isAxiosError(e) && e.response?.data?.detail != null
          ? String(e.response.data.detail)
          : e instanceof Error
            ? e.message
            : "Не удалось загрузить дневник";
      setDiaryError(message);
      setDiaryPhase("error");
    }
  }, [getAccessToken, navigate, validateSession]);

  const handleMealSaved = useCallback(() => {
    void loadDiary();
    setMealHistoryRefresh((n) => n + 1);
  }, [loadDiary]);

  const loadWeightMeasurements = useCallback(async () => {
    const request = ++weightRequest.current;
    setWeightPhase("loading");
    setWeightError(null);
    try {
      const token = getAccessToken() ?? localStorage.getItem(MEAL_MENTOR_ACCESS_TOKEN_KEY);
      if (!token) {
        navigate("/login", { replace: true });
        return;
      }
      const res = await getMyWeightMeasurements(token, weightPeriod);
      if (request !== weightRequest.current) return;
      setWeightMeasurements(res.items);
      setWeightPhase("ready");
    } catch (e) {
      if (request !== weightRequest.current) return;
      if (axios.isAxiosError(e) && e.response?.status === 401) {
        navigate("/login", { replace: true });
        return;
      }
      const message =
        axios.isAxiosError(e) && e.response?.data?.detail != null
          ? String(e.response.data.detail)
          : e instanceof Error
            ? e.message
            : "Не удалось загрузить взвешивания";
      setWeightError(message);
      setWeightPhase("error");
    }
  }, [getAccessToken, navigate, weightPeriod]);

  useEffect(() => {
    void validateSession();
  }, [validateSession]);

  useEffect(() => {
    if (!user) return;
    void loadDiary();
  }, [user?.id, loadDiary]);

  useEffect(() => {
    if (!user) return;
    void loadWeightMeasurements();
  }, [user?.id, loadWeightMeasurements]);

  const handleLogout = useCallback(async () => {
    await logout();
    navigate("/login", { replace: true });
  }, [logout, navigate]);

  const avatarFallback =
    user?.first_name?.trim()?.[0] ?? user?.username?.trim()?.[0] ?? user?.email?.trim()?.[0] ?? "U";

  const webDiaryToken = getAccessToken() ?? localStorage.getItem(MEAL_MENTOR_ACCESS_TOKEN_KEY) ?? "";
  const requestedMealIdRaw = searchParams.get("mealId");
  const requestedMealId = requestedMealIdRaw ? Number(requestedMealIdRaw) : null;

  const weightKg = snapshot?.weight?.weight_kg ?? user?.weight_kg ?? null;

  const closeWeightModal = useCallback(() => {
    if (weightSaving) return;
    setWeightModalOpen(false);
    setWeightSaveError(null);
  }, [weightSaving]);

  const handleSaveWeight = useCallback(async () => {
    const weight = Number(newWeightKg.replace(",", "."));
    if (!Number.isFinite(weight) || weight <= 0) {
      setWeightSaveError("Введите корректный вес.");
      return;
    }
    const token = getAccessToken() ?? localStorage.getItem(MEAL_MENTOR_ACCESS_TOKEN_KEY);
    if (!token) {
      navigate("/login", { replace: true });
      return;
    }
    setWeightSaving(true);
    setWeightSaveError(null);
    try {
      await addMyWeightMeasurement(token, {
        weight_kg: weight,
        ...(newWeightNotes.trim() ? { notes: newWeightNotes.trim() } : {}),
      });
      setWeightModalOpen(false);
      setNewWeightKg("");
      setNewWeightNotes("");
      await Promise.all([loadDiary(), loadWeightMeasurements()]);
    } catch (e) {
      const message =
        axios.isAxiosError(e) && e.response?.data?.detail != null
          ? String(e.response.data.detail)
          : e instanceof Error
            ? e.message
            : "Не удалось сохранить взвешивание";
      setWeightSaveError(message);
    } finally {
      setWeightSaving(false);
    }
  }, [
    getAccessToken,
    loadDiary,
    loadWeightMeasurements,
    navigate,
    newWeightKg,
    newWeightNotes,
  ]);

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-mm-bg px-6">
        <p className="text-base text-mm-muted">Загрузка дневника...</p>
      </div>
    );
  }

  if (diaryPhase === "error" && diaryError) {
    return (
      <AppShell activeNav="diary" avatarFallback={avatarFallback} onLogout={handleLogout} onMealSaved={handleMealSaved}>
        <div className="mx-auto flex max-w-lg flex-col items-center gap-4 p-8 text-center">
          <p className="text-lg font-semibold text-mm-ink">Не удалось загрузить данные</p>
          <p className="text-mm-muted">{diaryError}</p>
          <button
            type="button"
            onClick={() => void loadDiary()}
            className="mm-button mm-primary"
          >
            Попробовать снова
          </button>
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell
      activeNav="diary"
      avatarFallback={avatarFallback}
      onLogout={handleLogout}
      onMealSaved={handleMealSaved}
    >
      {({ openAddMealForDate }) => (
        <div className="journal">
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Дневник</h1>
          <div className="journal-switch" role="group" aria-label="Раздел дневника">
            {["Записи", "Статистика", "Вес"].map(label =>
              <button key={label} aria-pressed={tab === label} onClick={() => setTab(label)}>{label}</button>)}
          </div>
          {diaryPhase === "loading" && !snapshot && <p role="status">Загружаем дневник…</p>}
          <div hidden={tab !== "Записи"}>
          {webDiaryToken && snapshot ? (
            <MealHistoryDaySection
              today={snapshot.week.days[snapshot.week.days.length - 1]?.date}
              activityDays={snapshot.month?.days ?? snapshot.week.days}
              accessToken={webDiaryToken}
              nutritionTarget={nutritionTarget}
              refreshToken={mealHistoryRefresh}
              initialOpenMealId={Number.isFinite(requestedMealId) ? requestedMealId : null}
              onMealsChanged={handleMealSaved}
              onAddMealForDay={openAddMealForDate}
            />
          ) : null}

          </div>
          <div hidden={tab !== "Статистика"}><DiaryStatsCard snapshot={snapshot} /></div>
          <div hidden={tab !== "Вес"}>
          <WeightHistoryCard
            targetKg={user.target_weight_kg}
            onRetry={loadWeightMeasurements}
            weightKg={weightKg}
            items={weightMeasurements}
            phase={weightPhase}
            error={weightError}
            period={weightPeriod}
            onPeriodChange={setWeightPeriod}
            onAddWeight={() => {
              setNewWeightKg(weightKg != null ? weightKg.toFixed(1) : "");
              setWeightSaveError(null);
              setWeightModalOpen(true);
            }}
          />

          </div>
          <p className="text-sm text-mm-muted">Данные дневника не заменяют медицинскую консультацию. При хронических заболеваниях и аллергиях проконсультируйтесь со специалистом.</p>
          <Dialog open={weightModalOpen} busy={weightSaving} onClose={closeWeightModal} dismissOnBackdrop title="Добавить взвешивание">
            <form className="mt-4 space-y-4" onSubmit={event => { event.preventDefault(); if (!weightSaving) void handleSaveWeight(); }}>
              <label className="mm-field">Вес, кг
                <input type="number" step="0.1" min={1} required inputMode="decimal" value={newWeightKg} onChange={e => setNewWeightKg(e.target.value)} />
              </label>
              <label className="mm-field">Заметка
                <textarea className="rounded-xl border border-mm-muted bg-mm-paper p-3 text-base" rows={3} value={newWeightNotes} onChange={e => setNewWeightNotes(e.target.value)} />
              </label>
              {weightSaveError && <p role="alert" className="meal-error">{weightSaveError}</p>}
              <button className="mm-button mm-primary w-full" disabled={weightSaving}>{weightSaving ? "Сохраняем…" : "Сохранить"}</button>
            </form>
          </Dialog>
        </div>
      )}
    </AppShell>
  );
}
