import { useState } from "react";
import { createAdminPlan, deleteAdminPlan, updateAdminPlan, type AdminPlan } from "../../api/adminApi";
import { Button, Disclosure, Field, LoadingState, Panel } from "../ui";
import { Dialog } from "../ui/Dialog";
import { useConfirmation } from "./AdminConfirmDialog";
import { FEATURE_LABELS } from "../../admin/featurePresets";
import { featureValue, included } from "./values";
import { Features } from "./Features";

export function Plans({
  plans,
  failed,
  token,
  changed,
}: {
  plans?: AdminPlan[];
  failed?: boolean;
  token: string;
  changed: () => void;
}) {
  const [editing, setEditing] = useState<number | "new">();
  const [message, setMessage] = useState("");
  const plan = plans?.find((p) => p.id === editing);
  const close = () => setEditing(undefined);
  const { ask, confirmation, busy, receipt } = useConfirmation(changed);
  const system = plan && ["free", "standard", "premium"].includes(plan.code);
  function save(form: FormData) {
    const body = {
      code: String(form.get("code")).trim(),
      name: String(form.get("name")).trim(),
      description: String(form.get("description") || "") || null,
      price_amount: form.get("price") ? Number(form.get("price")) : null,
      currency: String(form.get("currency")).trim(),
      period_days: Number(form.get("days")),
      sort_order: Number(form.get("order")),
      is_active: form.has("active"),
    };
    ask({
      title: plan ? "Изменить тариф?" : "Создать тариф?",
      label: "Сохранить",
      description: (
        <>
          <strong>
            {body.name} · {body.code}
          </strong>
          <p>
            {body.period_days} дн. ·{" "}
            {body.price_amount == null ? "Цена не задана" : body.price_amount + " " + body.currency} ·{" "}
            {body.is_active ? "Активен" : "Отключён"}
          </p>
        </>
      ),
      send: () => (plan ? updateAdminPlan(token, plan.id, body) : createAdminPlan(token, body)),
      done: () => {
        setMessage("Тариф сохранён");
        close();
      },
    });
  }
  if (!plans) return <LoadingState />;
  if (failed) return null;
  return (
    <section className="adm-stack">
      <div className="adm-inline">
        <Button
          onClick={() => {
            setMessage("");
            setEditing("new");
          }}
        >
          Новый тариф
        </Button>
        {message && <span role="status">{message}</span>}
      </div>
      <div className="adm-catalog">
        {plans.map((p) => (
          <Panel key={p.id} className="adm-stack">
            <h2>{p.name}</h2>
            <p className="adm-muted">
              {p.code} · {p.is_active ? "Активен" : "Отключён"}
            </p>
            <strong>
              {p.price_amount == null
                ? "Цена не задана"
                : p.price_amount.toLocaleString("ru-RU") + " " + p.currency}{" "}
              · {p.period_days} дн.
            </strong>
            {p.description && <p>{p.description}</p>}
            <Disclosure summary="Функции и лимиты">
              {p.code === "standard" &&
                !p.features.some((f) => f.feature_key === "daily_meal_recognition_limit") && (
                  <p>10 успешных распознаваний фото и текста суммарно за локальные сутки по умолчанию.</p>
                )}
              {["additives", "ai_chat"]
                .filter(
                  (code) => included(p, code) && !p.features.some((f) => f.feature_key === code + "_enabled"),
                )
                .map((code) => (
                  <p key={code}>{code === "additives" ? "Добавки" : "Чат с ИИ"} · включено по умолчанию</p>
                ))}
              {p.features
                .filter((f) => !["curator_enabled", "allergens_enabled"].includes(f.feature_key))
                .map((f) => (
                  <div className="adm-row" key={f.id}>
                    <span>{FEATURE_LABELS[f.feature_key] ?? f.feature_name}</span>
                    <b>{featureValue(f)}</b>
                  </div>
                ))}
              {!p.features.length && !["standard", "premium"].includes(p.code) && <p>Нет явных настроек</p>}
            </Disclosure>
            <Button
              variant="soft"
              onClick={() => {
                setMessage("");
                setEditing(p.id);
              }}
            >
              Изменить тариф
            </Button>
          </Panel>
        ))}
      </div>
      {!plans.length && <p>Тарифов пока нет</p>}
      <Dialog
        open={editing === "new" || !!plan}
        className="adm-dialog"
        title={plan?.name ?? "Новый тариф"}
        busy={busy}
        onClose={close}
      >
        {receipt}
        <form
          className="adm-stack"
          onSubmit={(e) => {
            e.preventDefault();
            save(new FormData(e.currentTarget));
          }}
        >
          <div className="adm-pair">
            <Field
              label="Код"
              name="code"
              defaultValue={plan?.code}
              required
              readOnly={system}
              maxLength={64}
            />
            <Field label="Название" name="name" defaultValue={plan?.name} required maxLength={255} />
          </div>
          <label className="mm-field">
            Описание
            <textarea name="description" rows={3} defaultValue={plan?.description ?? ""} />
          </label>
          <div className="adm-pair">
            <Field
              label="Цена"
              name="price"
              type="number"
              min={0}
              defaultValue={plan?.price_amount ?? ""}
              placeholder="Не задана"
            />
            <Field
              label="Валюта"
              name="currency"
              defaultValue={plan?.currency ?? "RUB"}
              maxLength={8}
              required
            />
            <Field
              label="Срок, дней"
              name="days"
              type="number"
              min={1}
              defaultValue={plan?.period_days ?? 30}
              required
            />
            <Field
              label="Порядок"
              name="order"
              type="number"
              defaultValue={plan?.sort_order ?? 100}
              required
            />
          </div>
          <label className="adm-check">
            <input name="active" type="checkbox" defaultChecked={plan?.is_active ?? true} />
            Активен
          </label>
          <div className="adm-inline">
            <Button type="submit">Сохранить тариф</Button>
            {plan && !system && (
              <Button
                variant="quiet"
                onClick={() =>
                  ask({
                    title: "Удалить тариф?",
                    label: "Удалить",
                    destructive: true,
                    description: (
                      <p>
                        «{plan.name}» будет удалён. Если есть связанные подписки, сервер отключит тариф и
                        сохранит историю.
                      </p>
                    ),
                    send: () => deleteAdminPlan(token, plan.id),
                    done: (result) => {
                      setMessage(
                        (result as { deleted?: boolean }).deleted ? "Тариф удалён" : "Тариф отключён",
                      );
                      close();
                    },
                  })
                }
              >
                Удалить тариф
              </Button>
            )}
          </div>
        </form>
        {plan && <Features plan={plan} token={token} ask={ask} />}
      </Dialog>
      {confirmation}
    </section>
  );
}
