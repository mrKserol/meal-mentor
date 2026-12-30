import { PrivatePhoto } from "../PrivatePhoto";
import { useCallback, useEffect, useState } from "react";
import { Pill, Trash2 } from "lucide-react";
import { Button, IconButton, LoadingState } from "../ui";
import { ConfirmDialog, Dialog } from "../ui/Dialog";

import { deleteAdditive, listAdditives } from "../../api/additivesApi";
import type { AdditiveItem } from "../../types/additives";
import { SwipeDeleteRow } from "../common/SwipeDeleteRow";
import { EditAdditiveModal } from "./EditAdditiveModal";

type Props = {
  open: boolean;
  editable?: boolean;
  accessToken: string;
  onClose: () => void;
  onChanged: () => void;
};

export function AdditivesListModal({ editable, open, accessToken, onClose, onChanged }: Props) {
  const [pending, setPending] = useState<AdditiveItem | null>(null);
  const [items, setItems] = useState<AdditiveItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<AdditiveItem | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listAdditives(accessToken);
      setItems(res.items);
    } catch {
      setError("Не удалось загрузить список");
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  const handleDelete = async (id: number) => {
    if (deletingId != null) return;
    setDeletingId(id);
    try {
      await deleteAdditive(accessToken, id);
      await load();
      onChanged();
    } catch {
      setError("Не удалось удалить запись.");
    } finally {
      setPending(null);
      setDeletingId(null);
    }
  };

  return <Dialog open={open} title="Мои добавки" className="mm-supp" onClose={onClose}>
    {loading ? <LoadingState/> : error ? <div role="alert">{error}
      <Button variant="soft" onClick={load}>Повторить</Button></div> :
      items.length === 0 ? <p className="text-mm-muted">Добавок пока нет.</p> :
      items.map(item => <div key={item.id} className="flex items-center gap-1 border-b border-mm-line">
        <div className="min-w-0 flex-1">
          <SwipeDeleteRow disabled={deletingId != null} onDelete={() => setPending(item)} onOpen={() => setEditing(item)}>
            <div className="flex items-center gap-3 bg-mm-paper py-3 pr-1">
              {item.photo_thumb_url ? <PrivatePhoto src={item.photo_thumb_url} alt="" className="h-14 w-14 rounded-xl object-cover"/> :
                <span className="rounded-full bg-mm-soft p-3 text-primary"><Pill size={20}/></span>}
              <div className="min-w-0">
                <strong>{item.additive_name}</strong>
                <p className="text-sm text-mm-muted">{[item.serving_label, item.serving_size_g != null ? item.serving_size_g + " г" : null].filter(Boolean).join(" · ")}</p>
                <span className="text-sm font-semibold text-primary">{editable ? "Изменить" : "Посмотреть состав"}</span>
              </div>
            </div>
          </SwipeDeleteRow>
        </div>
        <IconButton label={"Удалить " + item.additive_name} onClick={() => setPending(item)}><Trash2 size={18}/></IconButton>
      </div>)}
    <ConfirmDialog open={!!pending} title="Удалить добавку из списка?" destructive confirmLabel="Удалить"
      message={pending?.additive_name} busy={deletingId != null} onClose={() => setPending(null)}
      onConfirm={() => { if (pending) void handleDelete(pending.id); }}/>
    <EditAdditiveModal open={!!editing} additive={editing} accessToken={accessToken} readOnly={!editable}
      onClose={() => setEditing(null)} onSaved={() => {void load(); onChanged();}}/>
  </Dialog>;
}
