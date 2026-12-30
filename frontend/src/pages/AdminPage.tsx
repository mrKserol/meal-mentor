import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChevronRight, RefreshCw } from "lucide-react";
import {
  deleteAdminUser,
  getAdminPlans,
  getAdminSubscriptions,
  getAdminUsers,
  type AdminSubscription,
  type AdminUser,
} from "../api/adminApi";
import { useAuth } from "../hooks/useAuth";
import { AppShell } from "../components/layout/AppShell";
import { Button, EmptyState, Field, IconButton, LoadingState, Panel, Select } from "../components/ui";
import { Catalog } from "../components/admin/AddonPanel";
import { Plans } from "../components/admin/Plans";
import { cancellation, UserCard } from "../components/admin/UserCard";
import { SwipeableUserRow } from "../components/admin/SwipeableUserRow";
import { useConfirmation, type Ask } from "../components/admin/AdminConfirmDialog";
import { date, filterUsers, identity, nameOf, statusLabel } from "../components/admin/values";

const sections = ["Пользователи", "Кураторы", "Тарифы", "Опции", "Подписки"] as const;
type Tab = (typeof sections)[number];
const size = 50;

function useRows<T>(read: () => Promise<T[]>, revision: number) {
  const [data, setData] = useState<{ rows: T[]; failed: boolean; source: typeof read; revision: number }>();
  useEffect(() => {
    let live = true;
    read()
      .then((rows) => {
        if (live) setData({ rows, failed: false, source: read, revision });
      })
      .catch(() => {
        if (live) setData({ rows: [], failed: true, source: read, revision });
      });
    return () => {
      live = false;
    };
  }, [read, revision]);
  return data?.source === read && data.revision === revision ? data : undefined;
}

export function AdminPage() {
  const { user, getAccessToken } = useAuth();
  const token = getAccessToken();
  return user && token ? <Admin key={user.id} actor={user.id} token={token} /> : <LoadingState />;
}

function Admin({ actor, token }: { actor: number; token: string }) {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const [tab, setTab] = useState<Tab>("Пользователи");
  const [uid, setUid] = useState<number>();
  const [catalogVersion, setCatalogVersion] = useState(0);
  const [planVersion, setPlanVersion] = useState(0);
  const reloadPlans = () => setPlanVersion((v) => v + 1);
  const [version, setVersion] = useState(0);
  const [query, setQuery] = useState("");
  const [serverQuery, setServerQuery] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [role, setRole] = useState("");
  const [curator, setCurator] = useState("");
  const [status, setStatus] = useState("");
  const [order, setOrder] = useState("");
  const [page, setPage] = useState(0);
  const [subStatus, setSubStatus] = useState("");
  const [subPage, setSubPage] = useState(0);
  const reload = () => setVersion((v) => v + 1);
  const { ask, confirmation, receipt } = useConfirmation(reload);
  const people = tab === "Пользователи" || tab === "Кураторы";
  const onlyCurators = tab === "Кураторы";
  const users = useRows(
    useCallback(
      () =>
        people
          ? getAdminUsers(token, {
              q: serverQuery || undefined,
              role: role || undefined,
              status: status || undefined,
              curator_enabled: onlyCurators ? "true" : curator || undefined,
              limit: size,
              offset: page * size,
            })
          : Promise.resolve([]),
      [people, onlyCurators, token, role, status, curator, serverQuery, page],
    ),
    version,
  );
  const plans = useRows(
    useCallback(() => getAdminPlans(token), [token]),
    planVersion,
  );
  const subscriptions = useRows(
    useCallback(
      () =>
        tab === "Подписки"
          ? getAdminSubscriptions(token, {
              status: subStatus || undefined,
              limit: size,
              offset: subPage * size,
            })
          : Promise.resolve([]),
      [token, tab, subStatus, subPage],
    ),
    version,
  );
  const filterCount = [role, curator, status, order].filter(Boolean).length;
  const shown = filterUsers(users?.rows ?? [], query, order);

  function reset() {
    setQuery("");
    setServerQuery("");
    setRole("");
    setStatus("");
    setCurator("");
    setOrder("");
    setPage(0);
  }
  function changeTab(next: Tab) {
    if (tab === next) return;
    reset();
    setTab(next);
    setFiltersOpen(false);
    setSubPage(0);
    setSubStatus("");
  }
  const failed = [
    users?.failed && "пользователей",
    plans?.failed && "тарифы",
    subscriptions?.failed && "подписки",
  ].filter(Boolean);
  return (
    <AppShell
      activeNav="admin"
      showMobileFab={false}
      avatarFallback={user?.first_name?.[0] ?? user?.email?.[0] ?? "A"}
      onLogout={async () => {
        await logout();
        navigate("/login", { replace: true });
      }}
    >
      <div className="adm">
        <header className="adm-heading">
          <h1>Администрирование</h1>
          <div className="adm-inline">
            <IconButton
              label="Обновить данные"
              disabled={!users || !plans || !subscriptions}
              onClick={() => {
                reload();
                reloadPlans();
                setCatalogVersion((n) => n + 1);
              }}
            >
              <RefreshCw size={18} />
            </IconButton>
            <Link className="mm-button mm-soft" to="/onboarding/profile">
              Мой профиль
            </Link>
          </div>
        </header>
        <nav className="adm-nav" aria-label="Разделы администрирования">
          {sections.map((t) => (
            <Button
              key={t}
              variant={t === tab ? "primary" : "quiet"}
              aria-pressed={t === tab}
              onClick={() => changeTab(t)}
            >
              {t}
            </Button>
          ))}
        </nav>
        {failed.length > 0 && (
          <div role="alert" className="adm-note">
            Не удалось загрузить {failed.join(", ")}.
            <Button
              variant="quiet"
              onClick={() => {
                reload();
                reloadPlans();
              }}
            >
              Повторить
            </Button>
          </div>
        )}
        {receipt}
        {people && (
          <Panel className="adm-stack">
            <div className="adm-filters">
              <Field
                label="Поиск на странице"
                type="search"
                placeholder="Имя, почта, ID, провайдер"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <Button
                className="adm-toggle"
                variant="soft"
                aria-expanded={filtersOpen}
                aria-controls="admin-filters"
                onClick={() => setFiltersOpen(!filtersOpen)}
              >
                Фильтры и сортировка{filterCount ? " · " + filterCount : ""}
              </Button>
              <div className="adm-controls" id="admin-filters" data-open={filtersOpen}>
                <Select
                  label="Администратор"
                  value={role}
                  onChange={(e) => {
                    setRole(e.target.value);
                    setPage(0);
                  }}
                >
                  <option value="">Все</option>
                  <option value="admin">Да</option>
                  <option value="user">Нет</option>
                </Select>
                {!onlyCurators && (
                  <Select
                    label="Куратор"
                    value={curator}
                    onChange={(e) => {
                      setCurator(e.target.value);
                      setPage(0);
                    }}
                  >
                    <option value="">Все</option>
                    <option value="true">Да</option>
                    <option value="false">Нет</option>
                  </Select>
                )}
                <Select
                  label="Статус"
                  value={status}
                  onChange={(e) => {
                    setStatus(e.target.value);
                    setPage(0);
                  }}
                >
                  <option value="">Все</option>
                  <option value="active">Активен</option>
                  <option value="blocked">Блокировка</option>
                </Select>
                <Select
                  label="Сортировка на странице"
                  value={order}
                  onChange={(e) => setOrder(e.target.value)}
                >
                  <option value="">Новые</option>
                  <option value="name">По имени</option>
                  <option value="id">По ID</option>
                  <option value="plan">Тариф</option>
                </Select>
              </div>
            </div>
            {(query || role || curator || status || order || serverQuery) && (
              <div className="adm-inline">
                {query.trim() && (
                  <Button
                    variant="soft"
                    onClick={() => {
                      setServerQuery(query.trim());
                      setQuery("");
                      setPage(0);
                    }}
                  >
                    Найти по имени или почте на всех страницах
                  </Button>
                )}
                {serverQuery && <span>Результаты для «{serverQuery}»</span>}
                <Button variant="quiet" onClick={reset}>
                  Сбросить
                </Button>
              </div>
            )}
            {onlyCurators && <p className="adm-muted">Доступ к дневнику выдаёт только его владелец.</p>}
            {!users ? (
              <LoadingState />
            ) : (
              !users.failed && (
                <>
                  {shown.length ? (
                    <UserTable users={shown} actor={actor} open={setUid} ask={ask} token={token} />
                  ) : (
                    <EmptyState title="Нет подходящих пользователей" detail="Измените поиск или фильтры." />
                  )}
                  <Pages page={page} count={users.rows.length} set={setPage} />
                </>
              )
            )}
          </Panel>
        )}
        {tab === "Тарифы" && (
          <Plans plans={plans?.rows} failed={plans?.failed} token={token} changed={reloadPlans} />
        )}
        {tab === "Опции" && (
          <Catalog key={catalogVersion} token={token} plans={plans?.rows ?? []} changed={reloadPlans} />
        )}
        {tab === "Подписки" && (
          <Panel className="adm-stack">
            <div className="adm-inline">
              <Select
                label="Статус подписки"
                value={subStatus}
                onChange={(e) => {
                  setSubStatus(e.target.value);
                  setSubPage(0);
                }}
              >
                <option value="">Вся история</option>
                {["active", "expired", "cancelled", "extended", "replaced"].map((s) => (
                  <option key={s} value={s}>
                    {statusLabel(s)}
                  </option>
                ))}
              </Select>
              <Button variant="soft" onClick={() => changeTab("Пользователи")}>
                Выбрать пользователя
              </Button>
            </div>
            {!subscriptions ? (
              <LoadingState />
            ) : (
              !subscriptions.failed && (
                <>
                  {subscriptions.rows.length ? (
                    <Subscriptions rows={subscriptions.rows} token={token} ask={ask} open={setUid} />
                  ) : (
                    <EmptyState title="Нет подписок" detail="Выберите пользователя для назначения тарифа." />
                  )}
                  <Pages count={subscriptions.rows.length} page={subPage} set={setSubPage} />
                </>
              )
            )}
          </Panel>
        )}
        {uid != null && (
          <UserCard
            key={uid}
            uid={uid}
            actor={actor}
            token={token}
            changed={reload}
            plans={plans?.rows ?? []}
            close={() => setUid(undefined)}
          />
        )}
        {confirmation}
      </div>
    </AppShell>
  );
}

function Pages({ page, count, set }: { page: number; count: number; set: (n: number) => void }) {
  if (!page && count < size) return null;
  return (
    <div className="adm-inline">
      <Button variant="soft" disabled={!page} onClick={() => set(page - 1)}>
        Назад
      </Button>
      <span>Страница {page + 1}</span>
      <Button variant="soft" disabled={count < size} onClick={() => set(page + 1)}>
        Далее
      </Button>
    </div>
  );
}

function UserTable({
  users,
  actor,
  open,
  ask,
  token,
}: {
  users: AdminUser[];
  actor: number;
  open: (id: number) => void;
  ask: Ask;
  token: string;
}) {
  return (
    <table className="adm-table">
      <thead>
        <tr>
          <th>Пользователь</th>
          <th>Провайдер</th>
          <th>Права</th>
          <th>Статус</th>
          <th>Тариф</th>
          <th>Действия</th>
        </tr>
      </thead>
      <tbody>
        {users.map((u) => {
          const rights =
            [u.role === "admin" && "Администратор", u.curator_enabled && "Куратор"]
              .filter(Boolean)
              .join(" · ") || "Пользователь";
          return (
            <tr key={u.id}>
              <td>
                <SwipeableUserRow
                  disabled={actor === u.id || u.role === "admin"}
                  onDeleteRequest={() =>
                    ask({
                      title: "Удалить пользователя?",
                      description:
                        identity(u) +
                        " · Учётная запись, питание и подписки будут удалены без возможности восстановления.",
                      label: "Удалить",
                      destructive: true,
                      send: () => deleteAdminUser(token, u.id),
                    })
                  }
                >
                  <button className="adm-person" onClick={() => open(u.id)}>
                    <strong>
                      {nameOf(u)}
                      {actor === u.id && " · Вы"}
                    </strong>
                    <small>
                      ID {u.id}
                      {u.email && u.email !== nameOf(u) && " · " + u.email}
                    </small>
                  </button>
                </SwipeableUserRow>
              </td>
              <td data-label="Провайдер">{u.provider ?? "–"}</td>
              <td data-label="Права">{rights}</td>
              <td data-label="Статус">
                <span className={u.status === "active" ? "adm-ok" : "adm-off"}>
                  {u.status === "active" ? "Активен" : "Заблокирован"}
                </span>
              </td>
              <td data-label="Тариф">
                <div>
                  {u.subscription_status}
                  {u.active_subscription_ends_at && <small>до {date(u.active_subscription_ends_at)}</small>}
                </div>
              </td>
              <td>
                <Button variant="soft" onClick={() => open(u.id)}>
                  Открыть <ChevronRight size={16} />
                </Button>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Subscriptions({
  rows,
  open,
  ask,
  token,
}: {
  rows: AdminSubscription[];
  open: (id: number) => void;
  ask: Ask;
  token: string;
}) {
  return (
    <table className="adm-table">
      <thead>
        <tr>
          <th>Пользователь</th>
          <th>Тариф</th>
          <th>Статус</th>
          <th>Оформление</th>
          <th>Срок</th>
          <th>Действия</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((s) => (
          <tr key={s.id}>
            <td>
              <button className="adm-person" onClick={() => open(s.user_id)}>
                <strong>{s.user_email || s.user_name || "ID " + s.user_id}</strong>
                <small>
                  ID {s.user_id} · Подписка № {s.id}
                </small>
              </button>
            </td>
            <td data-label="Тариф">{s.plan_name || s.plan}</td>
            <td data-label="Статус">{statusLabel(s.status)}</td>
            <td data-label="Оформление">
              {s.provider || "–"} · {s.payment_status || "–"}
            </td>
            <td data-label="Срок">
              {date(s.started_at)} – {date(s.ends_at)}
            </td>
            <td>
              <Button variant="soft" onClick={() => open(s.user_id)}>
                Управлять
              </Button>
              {s.status === "active" && (
                <Button variant="quiet" onClick={() => cancellation(token, s, ask)}>
                  Отменить подписку
                </Button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
