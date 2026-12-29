import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { Button, IconButton } from "./index";

type DialogProps = {
  open: boolean;
  title: string;
  onClose: () => void;
  busy?: boolean;
  className?: string;
  dismissOnBackdrop?: boolean;
  children: ReactNode;
};

export function Dialog({ open, title, onClose, busy, className = "", dismissOnBackdrop, children }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useLayoutEffect(() => {
    const dialog = ref.current;
    if (!dialog || !open) return;
    const trigger = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
  }, [open]);

  if (!open) return null;
  return (
    <dialog ref={ref} className={("mm-dialog " + className).trim()} aria-labelledby={titleId} aria-busy={busy}
      onMouseDown={(event) => {
        if (!dismissOnBackdrop || busy || event.target !== event.currentTarget) return;
        const bounds = event.currentTarget.getBoundingClientRect();
        if (event.clientX < bounds.left || event.clientX > bounds.right ||
            event.clientY < bounds.top || event.clientY > bounds.bottom) onClose();
      }}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}>
      <div className="flex items-center justify-between gap-3">
        <h2 id={titleId}>{title}</h2>
        <IconButton label="Закрыть" onClick={onClose} disabled={busy}><X aria-hidden size={20} /></IconButton>
      </div>
      {children}
    </dialog>
  );
}

type ConfirmProps = Omit<DialogProps, "children"> & {
  message: ReactNode;
  onConfirm: () => void;
  confirmLabel: string;
  cancelLabel?: string;
  destructive?: boolean;
};

export function ConfirmDialog({
  message, confirmLabel, cancelLabel = "Отмена", onConfirm, destructive, ...dialog
}: ConfirmProps) {
  return (
    <Dialog {...dialog}>
      <div className="my-4">{message}</div>
      <div className="flex flex-wrap gap-2">
        <Button className="flex-auto" variant="soft" onClick={dialog.onClose} disabled={dialog.busy}>
          {cancelLabel}
        </Button>
        <Button className="flex-auto" variant={destructive ? "danger" : "primary"}
          onClick={onConfirm} busy={dialog.busy}>{confirmLabel}</Button>
      </div>
    </Dialog>
  );
}
