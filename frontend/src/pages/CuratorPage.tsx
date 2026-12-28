import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { useNavigate } from "react-router-dom";

import { getCuratorUsers, type CuratorUserListItem } from "../api/curatorApi";
import { AppShell } from "../components/layout/AppShell";
import { useAuth } from "../hooks/useAuth";

function userLabel(u: CuratorUserListItem): string {
  return u.first_name || `ID ${u.id}`;
}

export function CuratorPage() {
  const navigate = useNavigate();
  const { user, validateSession, logout, getAccessToken } = useAuth();
  const [copied, setCopied] = useState(false);
  const [items, setItems] = useState<CuratorUserListItem[]>([]);
  const [phase, setPhase] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setPhase("loading");
    setError(null);
    try {
      const ok = await validateSession();
      const token = getAccessToken();
      if (!ok || !token) {
        navigate("/login", { replace: true });
        return;
      }
      const rows = await getCuratorUsers(token);
      setItems(rows);
      setPhase("ready");
    } catch (e) {
      const message =
        axios.isAxiosError(e) && e.response?.data?.detail != null
          ? String(e.response.data.detail)
          : e instanceof Error
            ? e.message
            : "Не удалось загрузить список пользователей";
      setItems([]);
      setError(message);
      setPhase("error");
    }
  }, [getAccessToken, navigate, validateSession]);

  useEffect(() => {
    if (user) void load();
  }, [user?.id, load]);

  useEffect(() => {
    let current = true;
    const sync = async () => {
      const token = getAccessToken();
      if (!token) return;
      try {
        const rows = await getCuratorUsers(token);
        if (current) setItems(rows);
      } catch {
        if (current) setItems([]);
      }
    };
    const timer = window.setInterval(sync, 15000);
    window.addEventListener("focus", sync);
    return () => {
      current = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", sync);
    };
  }, [getAccessToken]);

  const handleLogout = useCallback(async () => {
    await logout();
    navigate("/login", { replace: true });
  }, [logout, navigate]);

  const avatarFallback =
    user?.first_name?.trim()?.[0] ?? user?.username?.trim()?.[0] ?? user?.email?.trim()?.[0] ?? "U";

  return (
    <AppShell activeNav="home" avatarFallback={avatarFallback} onLogout={handleLogout} showMobileFab={false}>
      <div className="mx-auto w-full max-w-3xl p-4 pb-8 lg:p-8">
        <header className="mb-6">
          <h1 className="text-2xl font-bold text-slate-900">Режим куратора</h1>
          <p className="mt-1 text-sm text-slate-600">
            Дневники пользователей, которые разрешили вам доступ.
          </p>
          {user?.curator_code && (
            <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl bg-green-50 p-3">
              Ваш код <code className="font-bold tracking-wider">{user.curator_code}</code>
              <button className="text-sm font-semibold text-green-800" onClick={async () => {
                try {
                  await navigator.clipboard.writeText(user.curator_code!);
                  setCopied(true);
                } catch {
                  window.prompt("Скопируйте код", user.curator_code!);
                }
              }}>{copied ? "Скопировано" : "Скопировать"}</button>
            </div>
          )}
        </header>

        {phase === "loading" ? <p className="text-slate-500">Загрузка…</p> : null}
        {phase === "error" && error ? (
          <div className="rounded-xl border border-red-100 bg-red-50 p-4 text-sm text-red-700">{error}</div>
        ) : null}

        {phase === "ready" && items.length === 0 ? (
          <p className="rounded-xl border border-slate-200 bg-white p-8 text-center text-slate-500">
            Пока нет привязанных пользователей.
          </p>
        ) : null}

        <ul className="space-y-3">
          {items.map((u) => (
            <li key={u.id}>
              <button
                type="button"
                onClick={() => navigate(`/curator/users/${u.id}`)}
                className="w-full rounded-xl border border-slate-200 bg-white p-4 text-left shadow-sm transition hover:border-green-200 hover:bg-green-50/30"
              >
                <p className="text-lg font-semibold text-slate-900">{userLabel(u)}</p>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </AppShell>
  );
}
