import { Link } from "react-router-dom";

export function LegalLinks() {
  return (
    <nav aria-label="Юридическая информация" className="flex flex-wrap justify-center gap-x-4 gap-y-2 text-sm leading-relaxed text-slate-600">
      <Link to="/privacy" className="underline underline-offset-2 hover:text-green-700">Политика конфиденциальности</Link>
      <Link to="/terms" className="underline underline-offset-2 hover:text-green-700">Условия использования</Link>
    </nav>
  );
}
