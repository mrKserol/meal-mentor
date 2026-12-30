import { useLayoutEffect, useCallback, useEffect, useState } from "react";
import axios from "axios";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Eye } from "lucide-react";
import { authClient } from "../api/authApi";
import { getSessionTokens, tokenSubject } from "../api/sessionTokens";
import {
  getCuratorUserDiary, getCuratorUserMealsForDay, getCuratorUserNutritionTarget,
  getCuratorUserProfile, getCuratorUserWeightMeasurements, type CuratorUserProfile,
} from "../api/curatorApi";
import { CuratorUserProfileSummary } from "../components/curator/CuratorUserProfileSummary";
import { clientName, Roster, type RosterPhase } from "../components/curator/Roster";
import { DiaryStatsCard } from "../components/diary/DiaryStatsCard";
import { MealHistoryDaySection } from "../components/diary/MealHistoryDaySection";
import { WeightHistoryCard } from "../components/diary/WeightHistoryCard";
import { Button, ErrorState, LoadingState, Panel } from "../components/ui";
import { useAuth } from "../hooks/useAuth";
import { subscriptionOptionUrl } from "../utils/addons";
import type { DiarySnapshot, WeightMeasurementPeriod, WeightMeasurementPoint } from "../types/diary";
import type { NutritionTarget } from "../types/auth";

export function CuratorUserDiaryPage() {
  const { userId } = useParams();
  const { user } = useAuth();
  const [attempt, setAttempt] = useState(0);
  const id = Number(userId);
  return <AccessBoundary key={[user?.id, userId, attempt].join("/")} id={id}
    retry={() => setAttempt(n => n + 1)}/>;
}

type Failure = "denied" | "inactive" | "unavailable";

function failureFor(error: unknown): Failure {
  if (!axios.isAxiosError(error)) return "unavailable";
  if (error.response?.data?.detail === "Curator access required") return "inactive";
  return [403,404].includes(error.response?.status ?? 0) ? "denied" : "unavailable";
}

function AccessBoundary({ id, retry }: { id: number; retry: () => void }) {
  const { getAccessToken, user } = useAuth();
  const [failure, setFailure] = useState<Failure | null>(
    Number.isSafeInteger(id) && id > 0 ? null : "denied");
  const [covered, setCovered] = useState(document.hidden);

  useLayoutEffect(() => {
    if (failure) return;
    let active = true;
    let pending = false;
    let generation = 0;
    const session = getSessionTokens().sessionId;
    const prefix = "/curator/users/" + id + "/";
    const fail = (reason: Failure) => {
      if (active) setFailure(previous => previous ?? reason);
    };
    const interceptor = authClient.interceptors.response.use(undefined, error => {
      const path = error.config?.url || "";
      if (active && !axios.isCancel(error) && (path.startsWith(prefix)
        || (path.startsWith("/media/") && error.response?.status !== 404))) {
        fail(failureFor(error));
      }
      return Promise.reject(error);
    });
    const check = async (returning = false) => {
      if (pending) return;
      const token = getAccessToken();
      if (!token || tokenSubject(token) !== String(user?.id) || getSessionTokens().sessionId !== session) {
        fail("unavailable");
        return;
      }
      if (returning) setCovered(true);
      const request = generation;
      pending = true;
      try {
        await authClient.get(prefix + "access", {
          headers: { Authorization: "Bearer " + token }, timeout: 8000,
        });
        if (active && request === generation && !document.hidden) {
          if (getSessionTokens().sessionId !== session) fail("unavailable");
          else setCovered(false);
        }
      } catch (error) {
        fail(failureFor(error));
      } finally {
        if (request === generation) pending = false;
      }
    };
    const hide = () => {
      generation++;
      pending = false;
      setCovered(true);
    };
    const resume = () => void check(true);
    const visibility = () => {
      // A background response must not uncover a diary on return.
      hide();
      if (!document.hidden) resume();
    };
    const offline = () => fail("unavailable");
    const timer = window.setInterval(() => void check(), 10000);
    window.addEventListener("offline", offline);
    window.addEventListener("focus", resume);
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", resume);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      active = false;
      authClient.interceptors.response.eject(interceptor);
      window.clearInterval(timer);
      window.removeEventListener("offline", offline);
      window.removeEventListener("focus", resume);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", resume);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [failure, getAccessToken, id, user?.id]);

  // A failed check removes the private subtree, including native top-layer dialogs.
  if (failure) return <div className="journal max-w-xl">
    <Panel><ErrorState title={failure === "inactive" ? "Опция куратора неактивна" :
      failure === "denied" ? "Дневник недоступен" : "Не удалось подтвердить доступ"}
      detail={failure === "denied" ? "Владелец не предоставил доступ или отозвал согласие." :
        failure === "unavailable" ? "Проверьте соединение и повторите попытку." : undefined}
      action={<div className="flex flex-wrap justify-center gap-2">
        {failure === "unavailable" && <Button onClick={retry}>Повторить</Button>}
        {failure === "inactive" && <Link className="mm-button mm-primary" to={subscriptionOptionUrl("curator")}>Условия доступа</Link>}
        <Link className="mm-button mm-soft" to="/curator">К списку</Link>
      </div>}/></Panel>
  </div>;
  return <>
    {covered && <LoadingState title="Проверяем доступ…"/>}
    <div hidden={covered} className="coach-private">
      <ClientDiary id={id} onFailure={setFailure}/>
    </div>
  </>;
}

type DiaryData = { profile: CuratorUserProfile; snapshot: DiarySnapshot; target: NutritionTarget | null };

function ClientDiary({id, onFailure}: {id: number; onFailure: (failure: Failure) => void}) {
  const { getAccessToken, validateSession } = useAuth();
  const [data, setData] = useState<DiaryData>();
  const rosterPhase = useCallback((phase: RosterPhase) => {
    if (phase === "denied") onFailure("denied");
    if (phase === "error") onFailure("unavailable");
  }, [onFailure]);
  const [weightOpened, setWeightOpened] = useState(false);
  const [tab, setTab] = useState("Записи");
  const [wide, setWide] = useState(() => matchMedia("(min-width: 1200px)").matches);
  const meals = useCallback((token: string, day: string) => getCuratorUserMealsForDay(token,id,day), [id]);
  const goals = useCallback((token: string, day: string) => getCuratorUserNutritionTarget(token,id,day), [id]);
  useEffect(() => {
    const media = matchMedia("(min-width: 1200px)");
    const resize = () => setWide(media.matches);
    media.addEventListener("change", resize);
    return () => media.removeEventListener("change", resize);
  }, []);

  useEffect(() => {
    let live = true;
    async function load() {
      const valid = await validateSession();
      if (!live) return;
      if (!valid) return onFailure("unavailable");
      const token = getAccessToken();
      if (!token) return onFailure("unavailable");
      const [snapshot, target, profile] = await Promise.all([
        getCuratorUserDiary(token,id), getCuratorUserNutritionTarget(token,id), getCuratorUserProfile(token,id),
      ]);
      if (!live) return;
      if (profile.id !== id) return onFailure("denied");
      setData({snapshot, target: target.nutrition_target, profile});
    }
    void load().catch(error => { if (live) onFailure(failureFor(error)); });
    return () => { live = false; };
  }, [getAccessToken, id, onFailure, validateSession]);

  const token = getAccessToken();
  if (!data || !token) return <LoadingState title="Загружаем дневник…"/>;
  const {profile,snapshot,target} = data;
  const weight = snapshot.weight.weight_kg ?? profile.weight_kg;
  const days = snapshot.week.days;
  return <div className="journal coach">
    <header className="coach-heading">
      <Link className="journal-link gap-2" to="/curator"><ArrowLeft size={18}/>К списку</Link>
      <Link className="journal-link" to="/onboarding/profile">Мой профиль</Link>
    </header>
    <div>
      <h1>{clientName(profile)}</h1>
      <p className="mt-1 flex items-center gap-2 text-sm text-mm-muted">
        <Eye size={16} aria-hidden/>Доступ подтверждён · только чтение
      </p>
    </div>
    <div className="coach-client">
      <aside className="space-y-4">
        <CuratorUserProfileSummary profile={{...profile, weight_kg: weight}} target={target}/>
        {wide && <Roster selected={id} onPhase={rosterPhase}/>}
      </aside>
      <div className="space-y-4">
        <div className="journal-switch" role="group" aria-label="Раздел дневника">
          {["Записи", "Статистика", "Вес"].map(label =>
            <button key={label} aria-pressed={tab === label} onClick={() => {setTab(label); if (label === "Вес") setWeightOpened(true);}}>{label}</button>)}
        </div>
        <div hidden={tab !== "Записи"}>
          <MealHistoryDaySection accessToken={token} today={days[days.length - 1]?.date}
              activityDays={snapshot.month?.days ?? snapshot.week.days}
            nutritionTarget={target} readonly getMealsForDay={meals} getNutritionTargetForDay={goals}/>
        </div>
        <div hidden={tab !== "Статистика"}><DiaryStatsCard snapshot={snapshot}/></div>
        <div hidden={tab !== "Вес"}>
          {weightOpened && <ClientWeight id={id} weight={weight} goal={profile.target_weight_kg} onFailure={onFailure}/>}
        </div>
        <p className="text-sm text-mm-muted">При хронических заболеваниях и аллергиях проконсультируйтесь со специалистом.</p>
      </div>
    </div>
  </div>;
}

function ClientWeight({id, weight, goal, onFailure}: {
  id: number;
  weight: number | null;
  goal: number | null;
  onFailure: (failure: Failure) => void;
}) {
  const {getAccessToken} = useAuth();
  const [period, setPeriod] = useState<WeightMeasurementPeriod>("3m");
  const [items, setItems] = useState<WeightMeasurementPoint[]>();
  useEffect(() => {
    let live = true;
    const token = getAccessToken();
    if (!token) return onFailure("unavailable");
    void getCuratorUserWeightMeasurements(token,id,period).then(result => {
      if (live) setItems(result.items);
    }).catch(error => { if (live) onFailure(failureFor(error)); });
    return () => { live = false; };
  }, [getAccessToken, id, period, onFailure]);
  return <WeightHistoryCard weightKg={weight} targetKg={goal} readonly items={items ?? []}
    phase={items ? "ready" : "loading"} error={null} period={period}
    onPeriodChange={next => { if (next !== period) {setItems(undefined); setPeriod(next);} }}/>;
}
