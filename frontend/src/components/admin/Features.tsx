import { useRef, useState } from "react";
import {
  deletePlanFeature,
  deleteUserFeatureOverride,
  upsertPlanFeature,
  upsertUserFeatureOverride,
  type AdminPlan,
  type AdminUserDetail,
  type AdminPlanFeaturePayload,
} from "../../api/adminApi";
import { FEATURE_LABELS, FEATURE_PRESETS, getDefaultFeaturePayload } from "../../admin/featurePresets";
import { Button, Field, Select } from "../ui";
import { featureValue, identity } from "./values";
import type { Ask } from "./AdminConfirmDialog";

type Props = { token: string; ask: Ask } & (
  | { plan: AdminPlan; user?: never }
  | { user: AdminUserDetail; plan?: never }
);

export function Features({ plan, user, token, ask }: Props) {
  const rows = (plan?.features ?? user?.feature_overrides ?? []).filter(
    (r) => !["curator_enabled", "allergens_enabled"].includes(r.feature_key),
  );
  const keys = [...new Set<string>([...FEATURE_PRESETS, ...rows.map((r) => r.feature_key)])];
  const subject = plan ? plan.name : identity(user);
  const [key, setKey] = useState("");
  const picker = useRef<HTMLSelectElement>(null);
  const row = rows.find((r) => r.feature_key === key);
  const [kind, setKind] = useState<AdminPlanFeaturePayload["value_type"]>("boolean");
  function choose(next: string) {
    setKey(next);
    setKind(
      rows.find((r) => r.feature_key === next)?.value_type ?? getDefaultFeaturePayload(next).value_type,
    );
  }
  function save(form: FormData) {
    const raw = String(form.get("value") ?? "");
    const payload = {
      feature_key: key,
      value_type: kind,
      value_bool: kind === "boolean" ? raw === "yes" : null,
      value_int: kind === "limit" ? Number(raw) : null,
      value_text: kind === "text" ? raw : null,
    };
    const label = String(form.get("label") ?? FEATURE_LABELS[key] ?? key);
    ask({
      title: "Сохранить настройку?",
      label: "Сохранить",
      description: (
        <>
          <strong>{subject}</strong>
          <p>
            {label} · {featureValue(payload)}
          </p>
          <p>
            {plan
              ? "Настройка изменится для всего тарифа."
              : "Индивидуальное значение имеет приоритет над тарифом."}
          </p>
        </>
      ),
      send: () =>
        plan
          ? upsertPlanFeature(token, plan.id, key, { ...payload, feature_name: label })
          : upsertUserFeatureOverride(token, user.id, key, {
              ...payload,
              reason: String(form.get("reason") || "") || null,
            }),
      done: () => choose(""),
    });
  }
  return (
    <section className="adm-stack">
      <h3>{plan ? "Функции тарифа" : "Индивидуальные настройки"}</h3>
      {plan?.code === "standard" && !rows.some((f) => f.feature_key === "daily_meal_recognition_limit") && (
        <p className="adm-muted">Действует суточный лимит распознаваний Standard по умолчанию.</p>
      )}
      {!rows.length && <p className="adm-muted">Нет явных настроек</p>}
      {rows.map((f) => (
        <div key={f.id} className="adm-row">
          <div>
            <strong>{FEATURE_LABELS[f.feature_key] ?? f.feature_key}</strong>
            <small>{f.feature_key}</small>
            {"reason" in f && f.reason && <small>{f.reason}</small>}
            {"feature_name" in f && f.feature_name !== f.feature_key && <small>{f.feature_name}</small>}
          </div>
          <b>{featureValue(f)}</b>
          <Button
            variant="soft"
            onClick={() => {
              choose(f.feature_key);
              picker.current?.focus();
              picker.current?.scrollIntoView({ block: "center" });
            }}
          >
            Изменить
          </Button>
          <Button
            variant="quiet"
            onClick={() =>
              ask({
                title: "Убрать настройку?",
                label: "Убрать",
                destructive: true,
                description: (
                  <>
                    <strong>{subject}</strong>
                    <p>
                      {FEATURE_LABELS[f.feature_key] ?? f.feature_key} · {featureValue(f)}
                    </p>
                    <p>
                      {plan ? "Настройка будет удалена из тарифа." : "Снова будут действовать общие правила."}
                    </p>
                  </>
                ),
                send: () =>
                  plan
                    ? deletePlanFeature(token, plan.id, f.id)
                    : deleteUserFeatureOverride(token, user.id, f.feature_key),
                done: () => choose(""),
              })
            }
          >
            Убрать
          </Button>
        </div>
      ))}
      <Select ref={picker} label="Выберите настройку" value={key} onChange={(e) => choose(e.target.value)}>
        <option value="">Функция или лимит</option>
        {keys.map((k) => (
          <option key={k} value={k}>
            {FEATURE_LABELS[k] ?? k}
          </option>
        ))}
      </Select>
      {key && (
        <form
          className="adm-stack"
          key={key}
          onSubmit={(e) => {
            e.preventDefault();
            save(new FormData(e.currentTarget));
          }}
        >
          <p>{FEATURE_LABELS[key] ?? key}</p>
          <small>{key}</small>
          {plan && (
            <Field
              label="Название функции"
              name="label"
              required
              defaultValue={row && "feature_name" in row ? row.feature_name : (FEATURE_LABELS[key] ?? key)}
            />
          )}
          <Select label="Тип значения" value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
            <option value="boolean">Да или нет</option>
            <option value="limit">Лимит</option>
            <option value="text">Текст</option>
          </Select>
          {kind === "boolean" ? (
            <Select
              label="Значение"
              name="value"
              required
              defaultValue={row?.value_bool == null ? "" : row.value_bool ? "yes" : "no"}
            >
              <option value="">Выберите</option>
              <option value="yes">Да</option>
              <option value="no">Нет</option>
            </Select>
          ) : (
            <Field
              key={kind}
              label="Значение"
              required
              name="value"
              type={kind === "limit" ? "number" : "text"}
              defaultValue={(kind === "limit" ? row?.value_int : row?.value_text) ?? ""}
            />
          )}
          {user && (
            <Field
              label="Причина"
              name="reason"
              defaultValue={row && "reason" in row ? (row.reason ?? "") : ""}
            />
          )}
          <Button type="submit">Сохранить настройку</Button>
        </form>
      )}
    </section>
  );
}
