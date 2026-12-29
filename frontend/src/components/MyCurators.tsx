import { useEffect, useState } from "react";
import { Button, Field, Panel } from "./ui";
import { Dialog, ConfirmDialog } from "./ui/Dialog";
import axios from "axios";
import { authClient } from "../api/authApi";
import { useAuth } from "../hooks/useAuth";

type Link = { id: number; name: string; active: boolean };
type Preview = { name: string; confirmation: string };
const base = "/users/me/curators";

export function MyCurators() {
  const { getAccessToken } = useAuth();
  const [items, setItems] = useState<Link[]>([]);
  const [remove, setRemove] = useState<Link>();
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(true);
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
      if (operation === "remove") setRemove(undefined);
      setBusy(false);
    }
  }

  useEffect(() => { void run("list"); }, []);

  const close = () => {
    setOpen(false);
    setCode("");
    setPreview(undefined);
    setError("");
  };

  return (
    <Panel className="space-y-3">
      <h2>Мои кураторы</h2>
      {!items.length && !error && <p className="text-sm text-mm-muted">
        {busy && !open ? "Загружаем список…" : "Доступ к дневнику никому не выдан."}
      </p>}
      {items.map(item => (
        <div key={item.id} className="flex flex-wrap items-center justify-between gap-x-2 border-b border-mm-line">
          <div className="min-w-0 text-sm font-semibold">{item.name}
            {!item.active && <p className="text-mm-warning">Доступ приостановлен</p>}
          </div>
          <Button className="px-0 text-mm-danger" variant="quiet" disabled={busy}
            aria-label={"Отозвать доступ – " + item.name} onClick={() => setRemove(item)}>Отозвать доступ</Button>
        </div>
      ))}
      {!open && error && <p role="alert" className="text-sm text-mm-danger">{error}</p>}
      <Button className="w-full" variant="soft" disabled={busy && !open} onClick={() => { setError(""); setOpen(true); }}>
        Добавить куратора по коду
      </Button>
      <Dialog open={open} title={preview ? "Доступ к дневнику" : "Добавить куратора"} busy={busy} onClose={close}>
        <form className="mt-4 grid gap-4" onSubmit={event => {
          event.preventDefault();
          if (!busy && code.trim()) void run(preview ? "confirm" : "lookup");
        }}>
          {preview ? <div role="status">
            <strong>{preview.name}</strong>
            <p className="mt-2 text-sm leading-6">Разрешить этому специалисту читать ваш дневник, имя, данные профиля
            (дата рождения, рост, вес и активность), историю взвешиваний, цели питания, состав блюд,
            показатели добавок и фотографии блюд и добавок? Изменять записи куратор не сможет.
            Вы можете отозвать доступ в любое время.</p>
          </div> : <Field label="Код специалиста" maxLength={80} value={code}
            disabled={busy} onChange={e => setCode(e.target.value)} />}
          {error && <p role="alert" className="text-sm text-mm-danger">{error}</p>}
          <div className="flex flex-wrap gap-2">
            <Button className="grow" variant="quiet" disabled={busy} onClick={close}>Отмена</Button>
            <Button className="grow" type="submit" busy={busy} disabled={!code.trim()}>
              {preview ? "Разрешить доступ" : "Проверить код"}
            </Button>
          </div>
        </form>
      </Dialog>
      <ConfirmDialog open={!!remove} title="Отозвать доступ?" destructive busy={busy}
        message={remove?.name + " больше не сможет читать ваш дневник."}
        confirmLabel="Отозвать доступ" onClose={() => setRemove(undefined)}
        onConfirm={() => { if (remove) void run("remove", remove.id); }} />
    </Panel>
  );
}
