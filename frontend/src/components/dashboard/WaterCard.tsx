import { useRef, useState } from "react";
import axios from "axios";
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

const WATER_PRESETS = [100, 200, 250] as const;
const MAX_WATER_ML = 5000;

export function WaterCard({ amounts: { total, food, drinks }, open, onOpen, onClose, onSaved }: Props) {
  const { getAccessToken, validateSession } = useAuth();
  const [amount, setAmount] = useState("100");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const saving = useRef(false);
  const ml = Number(amount);
  const validAmount = amount.trim() !== "" && Number.isInteger(ml) && ml >= 1 && ml <= MAX_WATER_ML;
  const adjust = (delta: number) => setAmount(String(Math.min(MAX_WATER_ML, Math.max(1, (validAmount ? ml : 100) + delta))));
  const close = () => {
    setError(""); setAmount("100"); setUncertain(false); onClose();
    if (uncertain) onSaved();
  };
  async function save() {
    if (!validAmount || saving.current || uncertain) return;
    saving.current = true;
    setBusy(true);
    setError("");
    let sent = false;
    try {
      const valid = await validateSession();
      const token = getAccessToken();
      if (!valid || !token) throw new Error("Сессия истекла. Войдите снова.");
      const now = new Date();
      const time = [now.getHours(), now.getMinutes()].map(n => String(n).padStart(2, "0")).join(":");
      sent = true;
      await recordWaterIntake(token, { amount_ml: ml, intake_local_time: time });
      close();
      onSaved();
    } catch (e) {
      const status = axios.isAxiosError(e) ? e.response?.status : undefined;
      if (sent && (!status || status >= 500 || status === 408)) {
        setUncertain(true);
        setError("Ответ не получен. Закройте окно и проверьте историю воды перед повторной записью.");
      } else {
        setError(e instanceof Error ? e.message : "Не удалось записать воду.");
      }
    } finally {
      saving.current = false;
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
    <Dialog open={open} title="Записать воду" onClose={close} busy={busy} className="water-entry">
      <div className="my-4 divide-y divide-mm-line">
        <div className="day-fact py-3">Выпито отдельно <b>{drinks} мл</b></div>
        <div className="day-fact py-3">Из еды <b>{food} мл</b></div>
      </div>
      <div className="water-entry-stepper mb-3 flex items-center justify-between gap-2 rounded-xl bg-mm-bg p-2">
        <IconButton label="Уменьшить на 50 мл" disabled={busy || uncertain || (validAmount && ml <= 1)} onClick={() => adjust(-50)}><Minus /></IconButton>
        <div className="flex min-w-0 items-center justify-center gap-1 font-bold">
          <input aria-label="Объём воды, мл" type="number" inputMode="numeric" min={1} max={MAX_WATER_ML} step={1}
            value={amount} onChange={(e) => setAmount(e.target.value)} disabled={busy || uncertain}
            aria-invalid={!validAmount} className="water-entry-input" />
          <span aria-hidden>мл</span>
        </div>
        <IconButton label="Увеличить на 50 мл" disabled={busy || uncertain || (validAmount && ml >= MAX_WATER_ML)} onClick={() => adjust(50)}><Plus /></IconButton>
      </div>
      <div className="grid grid-cols-3 gap-2 mb-3" role="group" aria-label="Быстрый выбор объёма">
        {WATER_PRESETS.map(value => <Button key={value} variant="soft" disabled={busy || uncertain}
          aria-pressed={validAmount && ml === value} onClick={() => setAmount(String(value))}
          className="water-entry-preset">{value} мл</Button>)}
      </div>
      {!validAmount && <p role="alert" className="mb-3 text-sm text-mm-danger">Введите объём от 1 до 5000 мл.</p>}
      {error && <p role="alert" className="mb-3 text-mm-danger">{error}</p>}
      <Button className="w-full" busy={busy} disabled={!validAmount || uncertain} onClick={save}><Droplet size={18} aria-hidden />Записать</Button>
    </Dialog>
  </Panel>;
}
