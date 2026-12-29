import { PublicPage } from "../components/layout/PublicPage";
import { LEGAL_SUPPORT_EMAIL } from "../components/legal/legalDocuments";
import { Button, Field, Select, Panel } from "../components/ui";
import axios from "axios";
import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { register } from "../api/authApi";
import { InstallPwaHint } from "../components/InstallPwaHint";

interface RegisterFormState {
  telegram_username: string;
  first_name: string;
  sex: "male" | "female" | "other";
  birth_date: string;
  height_cm: string;
  weight_kg: string;
  activity_level: "1.2" | "1.375" | "1.55" | "1.725" | "1.9";
  target_weight_kg: string;
  email: string;
  password: string;
  confirm_password: string;
  terms: boolean;
}

const initialForm: RegisterFormState = {
  telegram_username: "",
  first_name: "",
  sex: "male",
  birth_date: "",
  height_cm: "",
  weight_kg: "",
  activity_level: "1.375",
  target_weight_kg: "",
  email: "",
  password: "",
  confirm_password: "",
  terms: false,
};

export function RegisterPage() {
  const navigate = useNavigate();
  const [form, setForm] = useState<RegisterFormState>(initialForm);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    if (
      !form.telegram_username ||
      !form.first_name ||
      !form.birth_date ||
      !form.height_cm ||
      !form.weight_kg ||
      !form.target_weight_kg ||
      !form.email ||
      !form.password ||
      !form.confirm_password
    ) {
      setError("Пожалуйста, заполните все обязательные поля.");
      return;
    }
    if (form.password !== form.confirm_password) {
      setError("Пароли не совпадают.");
      return;
    }
    if (!form.terms) {
      setError("Необходимо согласиться с условиями обслуживания.");
      return;
    }

    setIsSubmitting(true);
    try {
      await register({
        telegram_username: form.telegram_username,
        first_name: form.first_name,
        sex: form.sex,
        birth_date: form.birth_date,
        height_cm: Number(form.height_cm),
        weight_kg: Number(form.weight_kg),
        activity_level: form.activity_level,
        target_weight_kg: Number(form.target_weight_kg),
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
        email: form.email,
        password: form.password,
      });
      navigate("/login", { replace: true });
    } catch (requestError) {
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        setError(typeof detail === "string" ? detail : "Не удалось зарегистрироваться.");
      } else {
        setError("Произошла неизвестная ошибка.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <PublicPage wide>
      <Panel>
        <h1>Регистрация в Meal Mentor</h1>
        <form className="mt-6 grid gap-5" onSubmit={onSubmit}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Имя пользователя в Telegram" id="telegram_username"
              value={form.telegram_username}
              onChange={(e) => setForm((prev) => ({ ...prev, telegram_username: e.target.value }))} placeholder="my_username" type="text" />
            <Field label="Имя" autoComplete="given-name" id="first_name"
              value={form.first_name}
              onChange={(e) => setForm((prev) => ({ ...prev, first_name: e.target.value }))} placeholder="Иван" type="text" />
            <Select label="Пол" id="sex"
              value={form.sex}
              onChange={(e) => setForm((prev) => ({ ...prev, sex: e.target.value as RegisterFormState["sex"] }))}>
              <option value="male">Мужской</option>
              <option value="female">Женский</option>
              <option value="other">Другое</option>
            </Select>
            <Field label="Дата рождения" id="birth_date"
              value={form.birth_date}
              onChange={(e) => setForm((prev) => ({ ...prev, birth_date: e.target.value }))} type="date" />
            <Field label="Рост (см)" id="height_cm"
              value={form.height_cm}
              onChange={(e) => setForm((prev) => ({ ...prev, height_cm: e.target.value }))} placeholder="Рост (см)" type="number" />
            <Field label="Вес (кг)" id="weight_kg"
              value={form.weight_kg}
              onChange={(e) => setForm((prev) => ({ ...prev, weight_kg: e.target.value }))} placeholder="Вес (кг)" type="number" step="0.1" />
            <div className="min-w-0 sm:col-span-2">
              <Select label="Активность" id="activity_level"
                value={form.activity_level}
                onChange={(e) => setForm((prev) => ({ ...prev, activity_level: e.target.value as RegisterFormState["activity_level"] })) } >
                <option value="1.2">Сидячий образ жизни, без спорта</option>
                <option value="1.375">Лёгкая активность (тренировки 1–3 раза в неделю)</option>
                <option value="1.55">Средняя активность (интенсивные тренировки 3–5 раз в неделю)</option>
                <option value="1.725">Высокая активность (ежедневные нагрузки)</option>
                <option value="1.9"> Экстремальная активность (тяжёлый физический труд, профессиональный спорт) </option>
              </Select>
            </div>
            <Field label="Целевой вес (кг)" id="target_weight_kg"
              value={form.target_weight_kg}
              onChange={(e) => setForm((prev) => ({ ...prev, target_weight_kg: e.target.value }))} type="number" step="0.1" />
            <div className="min-w-0 sm:col-span-2">
              <Field label="Электронная почта" autoComplete="email" id="email"
                value={form.email}
                onChange={(e) => setForm((prev) => ({ ...prev, email: e.target.value }))} placeholder="example@mail.com" type="email" />
            </div>
            <Field label="Пароль" id="password"
              value={form.password}
              onChange={(e) => setForm((prev) => ({ ...prev, password: e.target.value }))} placeholder="••••••••" type="password" autoComplete="new-password" />
            <Field label="Подтвердите пароль" id="confirm_password"
              value={form.confirm_password}
              onChange={(e) => setForm((prev) => ({ ...prev, confirm_password: e.target.value }))} placeholder="••••••••" type="password" autoComplete="new-password" />
          </div>
          <div className="flex items-start gap-3 text-sm leading-6">
            <input id="terms" type="checkbox" className="mt-1 h-5 w-5 shrink-0" checked={form.terms}
              onChange={(e) => setForm((prev) => ({ ...prev, terms: e.target.checked }))} />
            <label htmlFor="terms">
              Я согласен с <a className="text-primary underline underline-offset-2" href="/terms" target="_blank" rel="noopener noreferrer">Условиями использования</a> и{" "}
                <a className="text-primary underline underline-offset-2" href="/privacy" target="_blank" rel="noopener noreferrer">Политикой конфиденциальности</a>
            </label>
          </div>
          {error && <p className="mm-alert" role="alert">{error}</p>}
          <Button type="submit" disabled={!form.terms} busy={isSubmitting}>
            {isSubmitting ? "Создание..." : "Создать аккаунт"}
          </Button>
        </form>
        <p className="mt-3 text-center">Уже есть аккаунт? <Link className="mm-button mm-quiet underline" to="/login">Войти</Link></p>
      </Panel>
      <footer className="mm-note mt-5 text-center">
        <a className="inline-flex min-h-11 items-center text-primary underline" href={"mailto:" + LEGAL_SUPPORT_EMAIL}>Нужна помощь с регистрацией?</a>
        <p>Meal Mentor использует ИИ для персонализации вашего плана питания. Ваши данные надежно защищены.</p>
      </footer>
      <InstallPwaHint />
    </PublicPage>
  );
}
