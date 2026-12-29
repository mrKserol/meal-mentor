import { Pencil } from "lucide-react";
import { useEffect, useRef, useState } from "react";

type EditableMealTitleProps = {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
};

export function EditableMealTitle({
  value,
  onChange,
  placeholder = "Приём пищи",
}: EditableMealTitleProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!editing) setDraft(value);
  }, [value, editing]);

  useEffect(() => {
    if (editing) inputRef.current?.focus();
  }, [editing]);

  const commit = () => {
    const next = draft.trim();
    onChange(next);
    setEditing(false);
  };

  if (editing) {
    return (
      <input
        ref={inputRef}
        aria-label="Название блюда"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            commit();
          }
          if (e.key === "Escape") {
            e.preventDefault();
            setDraft(value);
            setEditing(false);
          }
        }}
        className="w-full font-semibold"
        placeholder={placeholder}
      />
    );
  }

  const display = value.trim() || placeholder;

  return (
    <button
      type="button"
      onClick={() => setEditing(true)}
      className="flex w-full items-center justify-between gap-2 rounded-lg px-1 py-0.5 text-left text-lg font-semibold leading-snug text-mm-ink transition hover:bg-mm-bg"
      title="Нажмите, чтобы изменить название"
    >
      <span>{display}</span><Pencil size={18} aria-hidden className="shrink-0 text-mm-accent" />
    </button>
  );
}
