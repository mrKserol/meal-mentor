import { useState } from "react";
import { Droplet, Minus, Plus } from "lucide-react";
import { recordWaterIntake } from "../../api/additivesApi";
import { useAuth } from "../../hooks/useAuth";
import { Button, IconButton, Panel } from "../ui";
import { Dialog } from "../ui/Dialog";
import type { waterAmounts } from "./summary";

type Props = {
  amounts: ReturnType<typeof waterAmounts>;
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  onSaved: () => void;
};

export function WaterCard({ amounts: { total, food, drinks }, open, onOpen, onClose, onSaved }: Props) {
  const { getAccessToken, validateSession } = useAuth();
  const [ml, setMl] = useState(100);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const close = () => { setError(""); setMl(100); onClose(); };
  async function save() {
    setBusy(true);
    setError("");
    try {
      const valid = await validateSession();
      const token = getAccessToken();
      if (!valid || !token) throw new Error("Сессия истекла. Войдите снова.");
      const now = new Date();
      const time = [now.getHours(), now.getMinutes()].map(n => String(n).padStart(2, "0")).join(":");
      await recordWaterIntake(token, { amount_ml: ml, intake_local_time: time });
      close();
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось записать воду.");
    } finally {
      setBusy(false);
    }
  }
  return <Panel className="day-water space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2 text-mm-blue">
      <h2 className="flex items-center gap-1"><Droplet aria-hidden size={20} />Вода за день</h2>
      <b className="text-lg">{total} мл</b>
    </div>
    <div className="h-2 overflow-hidden rounded-full bg-mm-water" aria-hidden>
      <div className="h-full bg-mm-blue" style={{ width: (total ? drinks / total * 100 : 0) + "%" }} />
    </div>
    <div className="day-fact">Выпито отдельно <b>{drinks} мл</b></div>
    <div className="day-fact">В составе еды <b>{food} мл</b></div>
    <Button className="w-full bg-mm-water text-mm-blue" onClick={onOpen} aria-haspopup="dialog">
      <Plus size={18} aria-hidden />Записать воду
    </Button>
    <Dialog open={open} title="Записать воду" onClose={close} busy={busy}>
      <div className="my-5 flex items-center justify-between rounded-xl bg-mm-water p-2 text-mm-blue">
        <IconButton label="Уменьшить на 50 мл" disabled={busy || ml <= 50} onClick={() => setMl(ml - 50)}><Minus /></IconButton>
        <output className="text-xl font-bold">{ml} мл</output>
        <IconButton label="Увеличить на 50 мл" disabled={busy} onClick={() => setMl(ml + 50)}><Plus /></IconButton>
      </div>
      {error && <p role="alert" className="mb-3 text-mm-danger">{error}</p>}
      <Button className="w-full" busy={busy} onClick={save}>Записать {ml} мл</Button>
    </Dialog>
  </Panel>;
}
