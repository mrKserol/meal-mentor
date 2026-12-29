import { ConfirmDialog } from "../ui/Dialog";

type AdminConfirmDialogProps = {
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  onConfirm: () => void;
  onCancel: () => void;
  loading?: boolean;
};

export function AdminConfirmDialog({
  open,
  title,
  message,
  confirmLabel = "Да",
  cancelLabel = "Нет",
  onConfirm,
  onCancel,
  loading = false,
}: AdminConfirmDialogProps) {
  return (
    <ConfirmDialog open={open} title={title} message={message} destructive
      confirmLabel={confirmLabel} cancelLabel={cancelLabel} busy={loading}
      onClose={onCancel} onConfirm={onConfirm} />
  );
}
