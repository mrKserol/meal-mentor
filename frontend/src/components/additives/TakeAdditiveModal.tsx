import { useCallback, useEffect, useState } from "react";
import { tokenSubject } from "../../api/sessionTokens";
import { Link } from "react-router-dom";
import { Button, Field, LoadingState, Select } from "../ui";
import { Dialog } from "../ui/Dialog";

import { listAdditives, recordAdditiveIntake } from "../../api/additivesApi";
import type { AdditiveItem } from "../../types/additives";

type Props = {
  open: boolean;
  accessToken: string;
  dateYmd: string | null;
  onClose: () => void;
  onSaved: () => void;
};

export function TakeAdditiveModal(props: Props) {
  return props.open ? <Intake key={tokenSubject(props.accessToken)} {...props}/> : null;
}

function Intake({ open, accessToken, dateYmd, onClose, onSaved }: Props) {
  const [items, setItems] = useState<AdditiveItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [servings, setServings] = useState("1");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listAdditives(accessToken);
      setItems(res.items);
      setSelectedId(id => res.items.some(x => x.id === id) ? id : res.items[0]?.id ?? null);
    } catch {
      setError("Не удалось загрузить добавки");
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  useEffect(() => {
    void load();
  }, [load]);

  const servingsNum = parseFloat(servings.replace(",", "."));
  const canSubmit = selectedId != null && servingsNum > 0 && !Number.isNaN(servingsNum);

  const handleSubmit = async () => {
    if (saving || !canSubmit || selectedId == null) return;
    setSaving(true);
    setError(null);
    try {
      const now = new Date();
      const timeLocal = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
      await recordAdditiveIntake(accessToken, {
        additive_id: selectedId,
        servings_count: servingsNum,
        intake_local_date: dateYmd ?? undefined,
        intake_local_time: timeLocal,
      });
      onSaved();
      onClose();
    } catch {
      setError("Не удалось записать приём");
    } finally {
      setSaving(false);
    }
  };

  const selected = items.find(item => item.id === selectedId);
  return <Dialog open={open} title="Принять добавку" onClose={onClose} busy={saving} className="mm-supp">
    {dateYmd && <p className="text-mm-muted">{dateYmd.split("-").reverse().join(".")}</p>}
    {loading ? <LoadingState/> : !items.length ? error ?
      <Button variant="soft" onClick={load}>Повторить</Button> :
      <Link to="/onboarding/profile#additives" className="mm-button mm-soft">Создать добавку в профиле</Link> :
      <form onSubmit={e => {e.preventDefault(); void handleSubmit();}}>
        <Select label="Добавка" disabled={saving} value={selectedId ?? ""} onChange={e => setSelectedId(Number(e.target.value))}>
          {items.map(item => <option key={item.id} value={item.id}>{item.additive_name}</option>)}
        </Select>
        {selected && <div className="rounded-xl bg-mm-soft p-3">
          <strong>{selected.additive_name}</strong>
          <p>{selected.serving_label} {selected.serving_size_g != null && selected.serving_size_g + " г"}</p>
        </div>}
        <Field label="Количество порций" type="number" step="any" min="0" inputMode="decimal" disabled={saving}
          value={servings} onChange={e => setServings(e.target.value)}/>
        <Button type="submit" className="w-full" busy={saving} disabled={!canSubmit || !selected}>Записать приём</Button>
      </form>}
    {error && <p role="alert">{error}</p>}
  </Dialog>;
}
