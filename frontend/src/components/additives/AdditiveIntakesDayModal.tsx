import { tokenSubject } from "../../api/sessionTokens";
import { useCallback, useEffect, useState } from "react";
import { Pill, Trash2 } from "lucide-react";
import { Button, IconButton, LoadingState } from "../ui";
import { ConfirmDialog, Dialog } from "../ui/Dialog";
import { useAuth } from "../../hooks/useAuth";
import { AdditiveAccess } from "./AdditiveAccess";

import {
  deleteAdditiveIntake,
  getAdditiveIntakesForDay,
  recordWaterIntake,
} from "../../api/additivesApi";
import type { AdditiveIntakeItem } from "../../types/additives";
import { SwipeDeleteRow } from "../common/SwipeDeleteRow";
import { WaterButton } from "../common/WaterButton";
import { TakeAdditiveModal } from "./TakeAdditiveModal";

type Props = {
  open: boolean;
  dateYmd: string;
  accessToken: string;
  onClose: () => void;
  onChanged: () => void;
};

function ymdToRuShort(ymd: string): string {
  const [y, mo, da] = ymd.split("-").map(Number);
  const dt = new Date(y, mo - 1, da);
  return new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric" }).format(dt);
}

function intakeSummary(item: AdditiveIntakeItem): string | null {
  const parts: string[] = [];
  const n = item.nutrients;
  if (n.calories != null) parts.push(`${n.calories} ккал`);
  if (n.protein_g != null) parts.push(`Б ${n.protein_g} г`);
  if (n.fat_g != null) parts.push(`Ж ${n.fat_g} г`);
  if (n.carbs_g != null) parts.push(`У ${n.carbs_g} г`);
  return parts.length ? parts.join(" · ") : null;
}

export function AdditiveIntakesDayModal(props: Props) {
  return props.open ? <History key={tokenSubject(props.accessToken) + ":" + props.dateYmd} {...props}/> : null;
}

function History({ open, dateYmd, accessToken, onClose, onChanged }: Props) {
  const [pending, setPending] = useState<AdditiveIntakeItem | null>(null);
  const { user } = useAuth();
  const [items, setItems] = useState<AdditiveIntakeItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [takeOpen, setTakeOpen] = useState(false);
  const [waterSaving, setWaterSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await getAdditiveIntakesForDay(accessToken, dateYmd);
      setItems(res.items);
    } catch {
      setError("Не удалось загрузить");
    } finally {
      setLoading(false);
    }
  }, [accessToken, dateYmd]);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  const handleDelete = async (id: number) => {
    if (deletingId != null) return;
    setDeletingId(id);
    try {
      await deleteAdditiveIntake(accessToken, id);
      await load();
      onChanged();
    } catch {
      setError("Не удалось удалить запись.");
    } finally {
      setPending(null);
      setDeletingId(null);
    }
  };

  const handleWater = async (amountMl: number) => {
    setWaterSaving(true);
    try {
      const now = new Date();
      const timeLocal = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
      await recordWaterIntake(accessToken, {
        amount_ml: amountMl,
        intake_local_date: dateYmd,
        intake_local_time: timeLocal,
      });
      await load();
      onChanged();
    } catch {
      setError("Не удалось записать воду");
    } finally {
      setWaterSaving(false);
    }
  };

  return <Dialog open={open} title="Добавки и вода" className="mm-supp" onClose={onClose} busy={waterSaving}>
    <p className="text-mm-muted">{ymdToRuShort(dateYmd)}</p>
    {loading ? <LoadingState/> : error ? <div role="alert">{error}
      <Button variant="soft" onClick={load}>Повторить</Button></div> :
      items.length === 0 ? <p className="text-mm-muted">За этот день записей нет.</p> :
      items.map(item => <div key={item.id} className="flex items-center gap-1 border-b border-mm-line">
        <div className="min-w-0 flex-1">
          <SwipeDeleteRow disabled={deletingId != null} onDelete={() => setPending(item)} >
            <div className="flex items-center gap-3 bg-mm-paper py-3 pr-1">
              <time className="text-sm text-mm-muted">{item.time_local}</time>
              <div className="min-w-0">
                <strong>{item.additive_name_snapshot}</strong>
                <p className="text-sm text-mm-muted">{item.water_g != null ? item.water_g + " мл" : "Порций: " + item.servings_count}</p>
                <p className="text-sm">{intakeSummary(item)}</p>
              </div>
            </div>
          </SwipeDeleteRow>
        </div>
        <IconButton label={"Удалить " + item.additive_name_snapshot} onClick={() => setPending(item)}><Trash2 size={18}/></IconButton>
      </div>)}
    <ConfirmDialog open={!!pending} title="Удалить запись за день?" destructive confirmLabel="Удалить"
      message={pending?.additive_name_snapshot} busy={deletingId != null} onClose={() => setPending(null)}
      onConfirm={() => { if (pending) void handleDelete(pending.id); }}/>
    {user?.additives_enabled ?
      <Button className="w-full" onClick={() => setTakeOpen(true)}><Pill size={18}/>Принять добавку</Button> :
      <AdditiveAccess/>}
    <WaterButton saving={waterSaving} onRecord={handleWater} className="meal-water w-full"/>
    <TakeAdditiveModal open={takeOpen} accessToken={accessToken} dateYmd={dateYmd}
      onClose={() => setTakeOpen(false)} onSaved={() => {void load(); onChanged();}}/>
  </Dialog>;
}
