import { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { ChevronRight, Search } from "lucide-react";
import { Link } from "react-router-dom";
import { getCuratorUsers, type CuratorUserListItem } from "../../api/curatorApi";
import { useAuth } from "../../hooks/useAuth";
import { subscriptionOptionUrl } from "../../utils/addons";
import { Button, EmptyState, ErrorState, LoadingState, Panel } from "../ui";

export function clientName(person: CuratorUserListItem) {
  return person.first_name?.trim() || "ID " + person.id;
}

export function filterClients(items: CuratorUserListItem[], query: string) {
  const normalize = (s: string) => s.trim().toLocaleLowerCase("ru").replace(/ё/g, "е");
  return items.filter(person => normalize(clientName(person)).includes(normalize(query)));
}

export type RosterPhase = "loading" | "ready" | "error" | "denied";

export function Roster({ selected, onPhase }: { selected?: number; onPhase?: (phase: RosterPhase) => void }) {
  const { getAccessToken, validateSession } = useAuth();
  const [query, setQuery] = useState("");
  const [phase, setPhase] = useState<RosterPhase>("loading");
  const [items, setItems] = useState<CuratorUserListItem[]>([]);
  const running = useRef(false);
  const latest = useRef(0);

  const load = useCallback(async (initial = false) => {
    if (running.current) return;
    running.current = true;
    const request = ++latest.current;
    const commit = (next: RosterPhase, rows: CuratorUserListItem[] = []) => {
      if (request !== latest.current) return;
      setPhase(next);
      setItems(rows);
      onPhase?.(next);
    };
    if (initial) commit("loading");
    try {
      if (initial && !selected && !await validateSession()) return commit("error");
      const token = getAccessToken();
      if (!token || request !== latest.current) return commit("error");
      const rows = await getCuratorUsers(token);
      if (selected && !rows.some(row => row.id === selected)) return commit("denied");
      commit("ready", rows);
    } catch (error) {
      commit(axios.isAxiosError(error) && error.response?.status === 403 ? "denied" : "error");
    } finally {
      if (request === latest.current) running.current = false;
    }
  }, [getAccessToken, onPhase, selected, validateSession]);

  useEffect(() => {
    void load(true);
    const refresh = () => { if (!document.hidden) void load(); };
    const clear = () => {
      latest.current++;
      running.current = false;
      setItems([]);
      const next = document.hidden ? "loading" : "error";
      setPhase(next);
      onPhase?.(next);
    };
    const visibility = () => {
      if (document.hidden) clear();
      else void load();
    };
    const timer = window.setInterval(refresh, 15000);
    window.addEventListener("offline", clear);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      latest.current++;
      running.current = false;
      clearInterval(timer);
      window.removeEventListener("offline", clear);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [load, onPhase]);

  const shown = filterClients(items, query);
  return <Panel className="coach-roster">
    <h2>Подопечные</h2>
    {phase === "loading" ? <LoadingState title="Загружаем список…"/> :
      phase === "denied" ? <ErrorState title="Нет доступа к кабинету" detail="Проверьте, активна ли опция куратора."
        action={<Link className="mm-button mm-soft" to={subscriptionOptionUrl("curator")}>Условия доступа</Link>}/> :
      phase === "error" ? <ErrorState title="Не удалось загрузить список"
        action={<Button variant="soft" onClick={() => load(true)}>Повторить</Button>}/> :
      !items.length ? <EmptyState title="Нет доступных дневников" detail="Здесь появятся люди, которые разрешат вам читать их дневник."/> :
      <>
        <label className="coach-search">
          <Search size={19} aria-hidden/>
          <input type="search" aria-label="Поиск по имени" placeholder="Поиск по имени"
            value={query} onChange={event => setQuery(event.target.value)} />
        </label>
        {!shown.length && <p role="status" className="mt-4 text-mm-muted">Совпадений нет</p>}
        <ul>{shown.map(client => {
          const label = clientName(client);
          return <li key={client.id}>
            <Link to={"/curator/users/" + client.id} aria-current={client.id === selected ? "page" : undefined}>
              <span aria-hidden>{client.first_name?.trim()[0]?.toLocaleUpperCase("ru") || "#"}</span>
              <strong>{label}</strong><ChevronRight size={18} aria-hidden/>
            </Link>
          </li>;
        })}</ul>
      </>}
  </Panel>;
}
