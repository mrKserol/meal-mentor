import { forwardRef, useId, type ComponentPropsWithoutRef, type ReactNode } from "react";
import { AlertCircle, LoaderCircle } from "lucide-react";

const classes = (...names: (string | undefined)[]) => names.filter(Boolean).join(" ");
const variants = {
  primary: "mm-primary",
  soft: "mm-soft",
  quiet: "mm-quiet",
  danger: "mm-danger",
};

type ButtonProps = ComponentPropsWithoutRef<"button"> & {
  variant?: keyof typeof variants;
  busy?: boolean;
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", busy, disabled, className, children, type = "button", ...props }, ref,
) {
  return (
    <button {...props} type={type} ref={ref} disabled={disabled || busy} aria-busy={busy}
      className={classes("mm-button", variants[variant], className)}>
      {busy && <LoaderCircle aria-hidden size={18} className="motion-safe:animate-spin" />}
      {children}
    </button>
  );
});

export const IconButton = forwardRef<HTMLButtonElement, ButtonProps & { label: string }>(
  function IconButton({ label, className, ...props }, ref) {
    return <Button variant="quiet" title={label} {...props} ref={ref}
      aria-label={label} className={classes("mm-icon", className)} />;
  },
);

type LabelProps = { label: ReactNode; hint?: string; error?: string };
function useControl({ id, error, hint, "aria-invalid": invalid, "aria-describedby": describedBy }: {
  id?: string; error?: string; hint?: string; "aria-describedby"?: string;
  "aria-invalid"?: ComponentPropsWithoutRef<"input">["aria-invalid"];
}) {
  const generated = useId();
  const controlId = id || generated;
  const message = error || hint;
  const messageId = message ? controlId + "-message" : undefined;
  return {
    attrs: {
      id: controlId,
      "aria-invalid": error ? true : invalid,
      "aria-describedby": classes(describedBy, messageId) || undefined,
    },
    description: message && <small id={messageId} role={error ? "alert" : undefined}>{message}</small>,
  };
}

export const Field = forwardRef<HTMLInputElement, LabelProps & ComponentPropsWithoutRef<"input">>(
  function Field({ label, hint, error, ...props }, ref) {
    const { attrs, description } = useControl({ ...props, hint, error });
    return <div className="mm-field">
      <label htmlFor={attrs.id}>{label}</label>
      <input {...props} {...attrs} ref={ref} />
      {description}
    </div>;
  },
);

export const Select = forwardRef<HTMLSelectElement, LabelProps & ComponentPropsWithoutRef<"select">>(
  function Select({ label, hint, error, ...props }, ref) {
    const { attrs, description } = useControl({ ...props, hint, error });
    return <div className="mm-field">
      <label htmlFor={attrs.id}>{label}</label>
      <select {...props} {...attrs} ref={ref} />
      {description}
    </div>;
  },
);

export function Panel({ className, ...props }: ComponentPropsWithoutRef<"section">) {
  return <section {...props} className={classes("mm-panel", className)} />;
}

export function Disclosure({ summary, children, className, ...props }:
  ComponentPropsWithoutRef<"details"> & { summary: ReactNode }) {
  return <details {...props} className={classes("mm-disclosure", className)}>
    <summary>{summary}</summary>
    {children}
  </details>;
}

type StateProps = { title: string; detail?: ReactNode; action?: ReactNode };

export function LoadingState({ title = "Загружаем…" }: { title?: string }) {
  return <div role="status" className="mm-state">
    <LoaderCircle aria-hidden className="motion-safe:animate-spin" />{title}
  </div>;
}

export function ErrorState({ title, detail, action }: StateProps) {
  return <div className="mm-state">
    <div role="alert">
      <AlertCircle aria-hidden className="mx-auto mb-2 text-mm-danger" />
      <h2>{title}</h2>{detail && <p>{detail}</p>}
    </div>
    {action}
  </div>;
}

export function EmptyState({ title, detail, action }: StateProps) {
  return <div className="mm-state">
    <h2>{title}</h2>{detail && <p>{detail}</p>}{action}
  </div>;
}
