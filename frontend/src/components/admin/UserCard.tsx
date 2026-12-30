import { useEffect, useState } from "react";
import {
  cancelSubscription,
  changeBase,
  deleteAdminUser,
  getAdminUser,
  grantSubscription,
  updateAdminUser,
  type AdminPlan,
  type AdminSubscription,
  type AdminUserDetail,
} from "../../api/adminApi";
import { Button, Disclosure, ErrorState, Field, LoadingState, Select } from "../ui";
import { Dialog } from "../ui/Dialog";
import { getOptions, UserOptions, type Access } from "./AddonPanel";
import { useConfirmation, type Ask } from "./AdminConfirmDialog";
import { Features } from "./Features";
import { date, identity, statusLabel } from "./values";

export function cancellation(token: string, sub: AdminSubscription, ask: Ask) {
  ask({
    title: "Отменить подписку?",
    label: "Отменить подписку",
    destructive: true,
    replayable: true,
    description: (
      <>
        <strong>
          {sub.user_name || sub.user_email || "Пользователь"} · ID {sub.user_id}
        </strong>
        <p>
          {sub.plan_name || sub.plan} · до {date(sub.ends_at)}
        </p>
        <p>
          Переход на Free произойдёт сейчас. Данные и сроки отдельных опций сохранятся. Доступ к чату и
          добавкам зависит от тарифа и ручных настроек.
        </p>
      </>
    ),
    send: (id) => cancelSubscription(token, sub.id, id),
  });
}

function BasePlan({
  user,
  plans,
  token,
  ask,
}: {
  user: AdminUserDetail;
  plans: AdminPlan[];
  token: string;
  ask: Ask;
}) {
  const sub = user.active_subscription;
  const [nextId, setNextId] = useState("");
  const [period, setPeriod] = useState("");
  const choices = plans.filter(
    (p) => p.is_active && p.code !== "free" && p.id !== sub?.plan_id && p.code !== sub?.plan,
  );
  const next = choices.find((p) => p.id === Number(nextId));
  const days = Number(period || next?.period_days);
  const valid = Number.isSafeInteger(days) && days > 0;
  return (
    <section className="adm-stack">
      <h3>Основной тариф · {user.subscription_status}</h3>
      {sub && (
        <div className="adm-note">
          Подписка действует до {date(sub.ends_at)}. Можно продлить текущий срок, сменить тариф или отменить
          подписку.
        </div>
      )}
      <div className="adm-pair">
        <Select
          label={sub ? "Новый тариф" : "Тариф"}
          value={nextId}
          onChange={(e) => setNextId(e.target.value)}
        >
          <option value="">{sub ? "Оставить текущий" : "Выберите тариф"}</option>
          {choices.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.code})
            </option>
          ))}
        </Select>
        <Field
          label="Срок, дней"
          type="number"
          min={1}
          placeholder={next ? String(next.period_days) : "Введите срок"}
          value={period}
          onChange={(e) => setPeriod(e.target.value)}
        />
      </div>
      {next && (
        <p className="adm-muted">
          {next.name} · {next.code}
        </p>
      )}
      <div className="adm-inline">
        {sub && !next ? (
          <Button
            disabled={!valid}
            onClick={() =>
              ask({
                title: "Продлить подписку?",
                label: "Продлить",
                replayable: true,
                description: (
                  <>
                    <strong>
                      {identity(user)} · {sub.plan_name || sub.plan}
                    </strong>
                    <p>
                      К текущему сроку до {date(sub.ends_at)} добавится {days} дн. Тариф не изменится. Без
                      оплаты.
                    </p>
                  </>
                ),
                send: (id) => changeBase(token, sub.id, "extend", { days }, id),
              })
            }
          >
            Продлить
          </Button>
        ) : (
          <Button
            disabled={!next || !valid}
            onClick={() => {
              if (!next) return;
              const body = { plan_id: next.id, days };
              ask({
                title: sub ? "Сменить тариф?" : "Назначить подписку?",
                label: sub ? "Сменить" : "Назначить",
                replayable: true,
                description: (
                  <>
                    <strong>{identity(user)}</strong>
                    <p>
                      {user.subscription_status} → {next.name} · {days} дн. с момента подтверждения.
                    </p>
                    <p>
                      {sub && "Прежний период завершится сейчас. "}Сроки отдельных опций сохранятся. Без
                      оплаты.
                    </p>
                  </>
                ),
                send: (id) =>
                  sub
                    ? changeBase(token, sub.id, "change", body, id)
                    : grantSubscription(token, user.id, body, id),
              });
            }}
          >
            {sub ? "Сменить тариф" : "Назначить подписку"}
          </Button>
        )}
        {sub && (
          <Button variant="quiet" onClick={() => cancellation(token, sub, ask)}>
            Отменить подписку
          </Button>
        )}
      </div>
      <Disclosure summary="Последние подписки">
        {!user.subscriptions.length && <p>Нет подписок</p>}
        {user.subscriptions.map((s) => (
          <div key={s.id} className="adm-row">
            <div>
              <strong>{s.plan_name || s.plan}</strong>
              <small>
                № {s.id} · {date(s.started_at)} – {date(s.ends_at)}
              </small>
            </div>
            {statusLabel(s.status)}
          </div>
        ))}
      </Disclosure>
    </section>
  );
}

export function UserCard({
  uid,
  actor,
  token,
  plans,
  close,
  changed,
}: {
  uid: number;
  actor: number;
  token: string;
  plans: AdminPlan[];
  close: () => void;
  changed: () => void;
}) {
  const [data, setData] = useState<{ user: AdminUserDetail; access?: Access }>();
  const [failed, setFailed] = useState(false);
  const [revision, setRevision] = useState(0);
  const reload = () => setRevision((n) => n + 1);
  const { ask, confirmation, receipt, busy } = useConfirmation(() => {
    reload();
    changed();
  });
  useEffect(() => {
    let live = true;
    setFailed(false);
    setData(undefined);
    Promise.all([getAdminUser(token, uid), getOptions(token, uid).catch(() => undefined)])
      .then(([user, access]) => {
        if (live) setData({ user, access });
      })
      .catch(() => {
        if (live) setFailed(true);
      });
    return () => {
      live = false;
    };
  }, [token, uid, revision]);
  const user = data?.user;
  const self = uid === actor;
  const admin = user?.role === "admin";
  const blocked = user?.status === "blocked";
  return (
    <>
      <Dialog
        open
        className="adm-dialog"
        title={user ? identity(user) : "Пользователь"}
        busy={busy}
        onClose={close}
      >
        {receipt}
        {failed ? (
          <ErrorState title="Карточка недоступна" action={<Button onClick={reload}>Повторить</Button>} />
        ) : !user ? (
          <LoadingState />
        ) : (
          <div className="adm-stack">
            <p>
              {[user.email, user.username, user.telegram_id, user.provider]
                .filter((v) => v != null)
                .join(" · ")}
            </p>
            <p className="adm-muted">
              {blocked ? "Заблокирован" : "Активен"} · Создан {date(user.created_at)}
            </p>
            <section>
              <h3>Права доступа</h3>
              <div className="adm-inline">
                {(["Администратор", "Куратор"] as const).map((label) => {
                  const curator = label === "Куратор";
                  const checked = curator ? user.curator_enabled : admin;
                  return (
                    <label className="adm-check" key={label}>
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={self}
                        onChange={(e) => {
                          const value = e.target.checked;
                          ask({
                            title: "Изменить права?",
                            label: value ? "Выдать" : "Отключить",
                            destructive: !value,
                            description: (
                              <>
                                <strong>{identity(user)}</strong>
                                <p>
                                  {label} · {value ? "включить" : "отключить"}
                                </p>
                                {curator && (
                                  <p>
                                    Бессрочная ручная настройка без оплаты имеет приоритет над отдельной
                                    опцией. Доступ к дневнику разрешает только его владелец.
                                  </p>
                                )}
                              </>
                            ),
                            send: () =>
                              updateAdminUser(
                                token,
                                uid,
                                curator ? { curator_enabled: value } : { role: value ? "admin" : "user" },
                              ),
                          });
                        }}
                      />
                      {label}
                    </label>
                  );
                })}
              </div>
              {self && (
                <p className="adm-muted">
                  Свои права и статус защищены. Можно менять собственный тариф и лимиты.
                </p>
              )}
            </section>
            <BasePlan user={user} plans={plans} token={token} ask={ask} />
            {data.access ? (
              <UserOptions user={user} self={self} token={token} data={data.access} ask={ask} />
            ) : (
              <ErrorState
                title="Не удалось загрузить опции"
                action={<Button onClick={reload}>Повторить</Button>}
              />
            )}
            <Features user={user} token={token} ask={ask} />
            <div className="adm-inline">
              <Button
                variant="soft"
                disabled={self}
                onClick={() =>
                  ask({
                    title: blocked ? "Разблокировать пользователя?" : "Заблокировать пользователя?",
                    label: blocked ? "Разблокировать" : "Заблокировать",
                    destructive: !blocked,
                    description: (
                      <p>
                        {identity(user)} ·{" "}
                        {blocked ? "Снова сможет войти в приложение." : "Потеряет доступ к приложению."}
                      </p>
                    ),
                    send: () => updateAdminUser(token, uid, { status: blocked ? "active" : "blocked" }),
                  })
                }
              >
                {blocked ? "Разблокировать" : "Заблокировать"}
              </Button>
              <Button
                variant="danger"
                disabled={self || admin}
                onClick={() =>
                  ask({
                    title: "Удалить пользователя?",
                    label: "Удалить",
                    destructive: true,
                    description: (
                      <p>
                        {identity(user)} · Учётная запись, питание и подписки будут удалены без возможности
                        восстановления.
                      </p>
                    ),
                    send: () => deleteAdminUser(token, uid),
                    done: close,
                  })
                }
              >
                Удалить пользователя
              </Button>
            </div>
          </div>
        )}
      </Dialog>
      {confirmation}
    </>
  );
}
