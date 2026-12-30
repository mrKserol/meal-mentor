import { useEffect, useState } from "react";
import { authClient } from "../../api/authApi";
import {
  deleteUserFeatureOverride,
  upsertPlanFeature,
  type AdminPlan,
  type AdminUserDetail,
} from "../../api/adminApi";
import { FEATURE_LABELS } from "../../admin/featurePresets";
import type { Option } from "../../utils/addons";
import { Button, Disclosure, ErrorState, Field, LoadingState, Panel } from "../ui";
import { date, display, identity, included, statusLabel } from "./values";
import { useConfirmation, type Ask } from "./AdminConfirmDialog";

interface CatalogItem {
  code: string;
  display_name: string;
  price_kopecks: number | null;
  period_days: number | null;
  period_months: number | null;
  is_active: boolean;
  features: { daily_ai_chat_messages_limit?: number };
}
export interface Access {
  features: Record<string, unknown>;
  options: Option[];
  history: { id: number; code: string; starts_at: string; ends_at: string; status: string }[];
  events: { operation_id: string; actor_id: number | null; action: string; created_at: string }[];
}
const auth = (token: string) => ({ headers: { Authorization: "Bearer " + token } });
export const getOptions = (token: string, id: number) =>
  authClient.get<Access>("/admin/users/" + id + "/addons", auth(token)).then((r) => r.data);

export function Catalog({
  token,
  plans,
  changed,
}: {
  token: string;
  plans: AdminPlan[];
  changed: () => void;
}) {
  const [rows, setRows] = useState<CatalogItem[]>();
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);
  const reload = () => setAttempt((n) => n + 1);
  const { ask, confirmation, receipt } = useConfirmation(() => {
    reload();
    changed();
  });
  useEffect(() => {
    let live = true;
    setFailed(false);
    setRows(undefined);
    authClient
      .get<CatalogItem[]>("/admin/addons", auth(token))
      .then((r) => {
        if (live) setRows(r.data);
      })
      .catch(() => {
        if (live) setFailed(true);
      });
    return () => {
      live = false;
    };
  }, [token, attempt]);
  return (
    <section className="adm-stack">
      <p className="adm-muted">Оплата не подключена. Выдать опцию можно в карточке пользователя.</p>
      {receipt}
      {failed ? (
        <ErrorState title="Не удалось загрузить опции" action={<Button onClick={reload}>Повторить</Button>} />
      ) : !rows ? (
        <LoadingState />
      ) : rows.length === 0 ? (
        <p>Каталог пуст</p>
      ) : (
        <div className="adm-catalog">
          {rows.map((item) => (
            <Panel key={item.code} className="adm-stack">
              <h2>{item.display_name}</h2>
              <p className="adm-muted">
                {item.price_kopecks == null
                  ? "Цена не задана"
                  : (item.price_kopecks / 100).toLocaleString("ru-RU") + " ₽"}{" "}
                · {item.is_active ? "Доступна" : "Отключена"}
              </p>
              <form
                className="adm-stack"
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = new FormData(e.currentTarget);
                  const number = (key: string) => (form.get(key) ? Number(form.get(key)) : null);
                  const body = {
                    display_name: String(form.get("title")),
                    is_active: form.has("active"),
                    price_kopecks: number("price"),
                    ...(!item.period_months && { period_days: number("period") }),
                    ...(item.code === "ai_chat" && form.get("limit") && { chat_limit: number("limit") }),
                  };
                  ask({
                    title: "Изменить опцию?",
                    label: "Сохранить",
                    description: (
                      <p>
                        {body.display_name} ·{" "}
                        {body.is_active ? "Доступна для выдачи" : "Новая выдача отключена"} ·{" "}
                        {body.price_kopecks == null ? "Цена не задана" : body.price_kopecks + " коп."}
                        {item.period_months
                          ? " · " + item.period_months + " мес."
                          : " · " + (body.period_days == null ? "срок не задан" : body.period_days + " дн.")}
                        {body.chat_limit != null && " · сообщений в день " + body.chat_limit}
                      </p>
                    ),
                    send: () => authClient.patch("/admin/addons/" + item.code, body, auth(token)),
                  });
                }}
              >
                <Field
                  label="Название"
                  name="title"
                  required
                  maxLength={100}
                  defaultValue={item.display_name}
                />
                <Field
                  label="Цена, коп."
                  name="price"
                  type="number"
                  min={0}
                  defaultValue={item.price_kopecks ?? ""}
                  placeholder="Не задана"
                />
                {item.period_months ? (
                  <p>Календарных месяцев · {item.period_months}</p>
                ) : (
                  <Field
                    label="Срок, дней"
                    name="period"
                    type="number"
                    min={1}
                    defaultValue={item.period_days ?? ""}
                  />
                )}
                {item.code === "ai_chat" && (
                  <Field
                    label="Сообщений в день для отдельной опции"
                    name="limit"
                    type="number"
                    min={-1}
                    required={item.features.daily_ai_chat_messages_limit != null}
                    defaultValue={item.features.daily_ai_chat_messages_limit ?? ""}
                  />
                )}
                <label className="adm-check">
                  <input name="active" type="checkbox" defaultChecked={item.is_active} />
                  Доступна для выдачи
                </label>
                <Button type="submit">Сохранить опцию</Button>
              </form>
              {item.code === "curator" ? (
                <p className="adm-muted">Независима от тарифа. Доступ к дневнику разрешает его владелец.</p>
              ) : (
                <fieldset>
                  <legend>Включено в тариф</legend>
                  {plans
                    .filter((p) => p.code !== "free")
                    .map((p) => (
                      <label key={p.id} className="adm-check">
                        <input
                          type="checkbox"
                          checked={included(p, item.code)}
                          onChange={(e) => {
                            const value_bool = e.target.checked;
                            const key = item.code + "_enabled";
                            ask({
                              title: "Изменить состав тарифа?",
                              label: value_bool ? "Включить" : "Отключить",
                              destructive: !value_bool,
                              description: (
                                <p>
                                  {item.display_name} · для всех пользователей тарифа «{p.name}».
                                  Индивидуальные настройки сохранятся.
                                </p>
                              ),
                              send: () =>
                                upsertPlanFeature(token, p.id, key, {
                                  feature_key: key,
                                  feature_name: item.display_name,
                                  value_type: "boolean",
                                  value_bool,
                                }),
                            });
                          }}
                        />
                        {p.name}
                      </label>
                    ))}
                </fieldset>
              )}
            </Panel>
          ))}
        </div>
      )}
      {confirmation}
    </section>
  );
}

export function UserOptions({
  token,
  user,
  self,
  data,
  ask,
}: {
  token: string;
  user: AdminUserDetail;
  self: boolean;
  data: Access;
  ask: Ask;
}) {
  return (
    <section className="adm-stack">
      <h3>Опции пользователя</h3>
      {data.options.map((item) => (
        <div key={item.code} className="adm-option">
          <strong>{item.display_name}</strong>
          <p>
            {item.enabled ? "Включено" : "Отключено"} ·{" "}
            {item.source === "manual"
              ? "ручная настройка"
              : item.included
                ? "входит в тариф"
                : item.grant_id
                  ? "отдельная опция"
                  : item.eligible
                    ? self
                      ? "выдача себе недоступна"
                      : "можно выдать"
                    : "выдача недоступна"}
          </p>
          {item.ends_at && <p>Отдельный срок до {date(item.ends_at)}</p>}
          {item.source === "manual" && !(self && item.code === "curator") && (
            <Button
              variant="soft"
              onClick={() =>
                ask({
                  title: "Снять ручную настройку?",
                  label: "Снять",
                  description: (
                    <p>
                      {identity(user)} · {item.display_name}. Снова будут действовать общие правила.
                    </p>
                  ),
                  send: () => deleteUserFeatureOverride(token, user.id, item.code + "_enabled"),
                })
              }
            >
              Снять ручную настройку
            </Button>
          )}
          {item.grant_id && (
            <Button
              variant="quiet"
              onClick={() =>
                ask({
                  title: "Отозвать опцию?",
                  label: "Отозвать",
                  destructive: true,
                  replayable: true,
                  description: (
                    <p>
                      {identity(user)} · {item.display_name} до {date(item.ends_at)}. Отдельный срок
                      завершится сейчас. Тариф и ручные настройки сохранятся.
                    </p>
                  ),
                  send: (id) =>
                    authClient.post(
                      "/admin/addon-grants/" + item.grant_id + "/revoke",
                      { operation_id: id },
                      auth(token),
                    ),
                })
              }
            >
              Отозвать опцию
            </Button>
          )}
          {!self && !item.grant_id && !item.included && item.eligible && item.source !== "manual" && (
            <form
              className="adm-inline"
              onSubmit={(e) => {
                e.preventDefault();
                const days = Number(new FormData(e.currentTarget).get("days"));
                ask({
                  title: "Выдать опцию без оплаты?",
                  label: "Выдать",
                  replayable: true,
                  description: (
                    <p>
                      {identity(user)} · {item.display_name} на {days} дн. с момента выдачи.
                      {item.code === "curator" && " Для чтения дневника нужно отдельное согласие владельца."}
                    </p>
                  ),
                  send: (id) =>
                    authClient.post(
                      "/admin/users/" + user.id + "/addons",
                      { code: item.code, days, operation_id: id },
                      auth(token),
                    ),
                });
              }}
            >
              <Field label="Дней" name="days" type="number" min={1} required />
              <Button type="submit" variant="soft">
                Выдать опцию
              </Button>
            </form>
          )}
        </div>
      ))}
      <Disclosure summary="Действующие функции и лимиты">
        {Object.entries(data.features).map(([key, v]) => (
          <div className="adm-row" key={key}>
            <span>{FEATURE_LABELS[key] ?? key}</span>
            <b>{display(v)}</b>
          </div>
        ))}
      </Disclosure>
      <Disclosure summary="История доступа">
        {!data.history.length && !data.events.length && <p>Нет записей</p>}
        {data.history.map((h) => (
          <p key={h.id}>
            {h.code} · {statusLabel(h.status)} · {date(h.starts_at)} – {date(h.ends_at)}
          </p>
        ))}
        {data.events.map((e) => (
          <p key={e.operation_id}>
            {date(e.created_at)} · {e.action} · ID {e.actor_id ?? "–"}
          </p>
        ))}
      </Disclosure>
    </section>
  );
}
