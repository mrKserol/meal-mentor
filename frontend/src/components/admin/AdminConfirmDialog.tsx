import { useRef, useState, type ReactNode } from "react";
import axios from "axios";
import { Dialog } from "../ui/Dialog";
import { Button } from "../ui";

type Intent = {
  title: string;
  description: ReactNode;
  label: string;
  destructive?: boolean;
  replayable?: boolean;
  send: (id: string) => Promise<unknown>;
  done?: (result: unknown) => void;
};

export type Ask = (intent: Intent) => void;

export function errorText(error: unknown) {
  if (!axios.isAxiosError(error)) return "Не удалось выполнить запрос.";
  const detail = error.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join(". ");
  return "Сервер не подтвердил операцию.";
}

export function useConfirmation(refresh: () => void) {
  const [pending, setPending] = useState<(Intent & { id: string }) | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(false);
  const [receipt, setReceipt] = useState("");
  const lock = useRef(false);

  const ask: Ask = (intent) => {
    if (pending || lock.current) return;
    setReceipt("");
    setError("");
    setRetry(false);
    setPending({ ...intent, id: crypto.randomUUID() });
  };
  function close() {
    if (lock.current) return;
    setPending(null);
    if (error) refresh();
  }
  async function submit() {
    if (!pending || lock.current || (error && !retry)) return;
    lock.current = true;
    setBusy(true);
    let result: unknown;
    try {
      result = await pending.send(pending.id);
    } catch (e) {
      const status = axios.isAxiosError(e) ? e.response?.status : undefined;
      const uncertain = !status || status >= 500 || status === 408;
      setRetry(uncertain && !!pending.replayable);
      setError(
        uncertain
          ? "Ответ не получен. " +
              (pending.replayable
                ? "Повтор использует тот же номер операции."
                : "Закройте окно и проверьте обновлённые данные.")
          : (status === 409 ? "Конфликт. " : "") + errorText(e),
      );
      return;
    } finally {
      lock.current = false;
      setBusy(false);
    }
    setPending(null);
    setError("");
    setReceipt("Изменения сохранены");
    pending.done?.(result);
    refresh();
  }
  const confirmation = pending && (
    <Dialog open title={pending.title} busy={busy} onClose={close} className="adm-confirm">
      <div className="my-4 space-y-3">{pending.description}</div>
      {error && (
        <p role="alert" className="mb-4 text-mm-danger">
          {error}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="soft" onClick={close} disabled={busy}>
          {error ? "Закрыть и обновить" : "Отмена"}
        </Button>
        {(!error || retry) && (
          <Button variant={pending.destructive ? "danger" : "primary"} busy={busy} onClick={submit}>
            {retry ? "Повторить" : pending.label}
          </Button>
        )}
      </div>
    </Dialog>
  );
  return {
    ask,
    busy,
    confirmation,
    receipt: receipt && (
      <p className="adm-note" role="status">
        {receipt}
      </p>
    ),
  };
}
