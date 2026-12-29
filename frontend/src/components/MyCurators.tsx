import { useEffect, useState } from "react";
import axios from "axios";
import { authClient } from "../api/authApi";
import { useAuth } from "../hooks/useAuth";

type Link = { id: number; name: string; active: boolean };
type Preview = { name: string; confirmation: string };
const base = "/users/me/curators";
const action = "rounded-xl bg-green-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50";

export function MyCurators() {
  const { getAccessToken } = useAuth();
  const [items, setItems] = useState<Link[]>([]);
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(operation: "list" | "lookup" | "confirm" | "remove", id?: number) {
    const headers = { Authorization: `Bearer ${getAccessToken()}` };
    setBusy(true);
    setError("");
    try {
      if (operation === "lookup") {
        const { data } = await authClient.post<Preview>(base + "/lookup", { code }, { headers });
        setPreview(data);
        return;
      }
      if (operation === "confirm") {
        await authClient.post(base, { confirmation: preview?.confirmation, consent: true }, { headers });
        setOpen(false);
        setCode("");
        setPreview(undefined);
      }
      if (operation === "remove") await authClient.delete(base + "/" + id, { headers });
      setItems((await authClient.get<Link[]>(base, { headers })).data);
    } catch (e) {
      const detail = axios.isAxiosError(e) && e.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "Не удалось обновить список кураторов");
      setPreview(undefined);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => { void run("list"); }, []);

  return (
    <section className="mb-6 space-y-4 rounded-2xl border border-slate-200 bg-white p-5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-lg font-bold">Мои кураторы</h2>
        {!open && <button className={action} disabled={busy} onClick={() => setOpen(true)}>Добавить куратора по коду</button>}
      </div>
      {items.length > 0 && <h3 className="font-semibold">Ваши кураторы</h3>}
      {items.map(item => (
        <div key={item.id} className="flex flex-wrap justify-between gap-2">
          <span>{item.name}{!item.active && " · доступ приостановлен"}</span>
          <button className="text-sm font-semibold text-red-700" disabled={busy}
            onClick={() => {
              if (window.confirm(`Отозвать доступ к дневнику у куратора «${item.name}»?`)) void run("remove", item.id);
            }}>Отозвать доступ</button>
        </div>
      ))}
      {open && <div className="space-y-3 rounded-xl bg-slate-50 p-4">
        {preview ? <>
          <strong>{preview.name}</strong>
          <p className="text-sm">Разрешить этому специалисту читать ваш дневник, имя, данные профиля
            (дата рождения, рост, вес и активность), историю взвешиваний, цели питания, состав блюд,
            показатели добавок и фотографии блюд и добавок? Изменять записи куратор не сможет.
            Вы можете отозвать доступ в любое время.</p>
          <button className={action} disabled={busy} onClick={() => void run("confirm")}>Разрешить доступ</button>
        </> : <>
          <input className="block w-full rounded-lg border p-3" placeholder="Введите код куратора"
            maxLength={80} value={code} disabled={busy} onChange={e => setCode(e.target.value)} />
          <button className={action} disabled={busy || !code.trim()} onClick={() => void run("lookup")}>Проверить код</button>
        </>}
        <button className="ml-3 text-sm" disabled={busy} onClick={() => {
          setOpen(false); setCode(""); setPreview(undefined); setError("");
        }}>Отмена</button>
      </div>}
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    </section>
  );
}
