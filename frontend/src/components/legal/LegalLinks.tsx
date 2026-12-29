import { Link } from "react-router-dom";

export function LegalLinks() {
  return (
    <nav aria-label="Юридическая информация" className="flex flex-wrap justify-center gap-x-4 gap-y-0 text-sm leading-relaxed text-slate-600">
      <Link to="/privacy" className="inline-flex min-h-11 items-center text-primary underline underline-offset-4">Политика конфиденциальности</Link>
      <Link to="/terms" className="inline-flex min-h-11 items-center text-primary underline underline-offset-4">Условия использования</Link>
    </nav>
  );
}
