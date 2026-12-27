import { useEffect } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import { LegalLinks } from "../components/legal/LegalLinks";
import { LEGAL_SUPPORT_EMAIL, privacyPolicy, termsOfUse } from "../components/legal/legalDocuments";

export function LegalPage({ kind }: { kind: "privacy" | "terms" }) {
  const { isAuthenticated } = useAuth();
  const documentContent = kind === "privacy" ? privacyPolicy : termsOfUse;
  useEffect(() => {
    const previous = document.title;
    document.title = documentContent.title + " | Meal Mentor";
    window.scrollTo(0, 0);
    return () => { document.title = previous; };
  }, [documentContent.title]);
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 px-4 py-4 sm:px-6">
          <Link to={isAuthenticated ? "/dashboard" : "/login"} className="inline-flex items-center gap-2 font-bold text-green-700">
            <img src="/icons/smallicon.png" alt="" width={32} height={32} className="h-8 w-8 object-contain" />
            Meal Mentor
          </Link>
          <Link to={isAuthenticated ? "/dashboard" : "/login"} className="rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium hover:bg-slate-50">
            {isAuthenticated ? "В приложение" : "Войти"}
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-3xl px-4 py-6 sm:px-6 sm:py-10">
        <article className="rounded-xl border border-slate-200 bg-white p-5 sm:p-8">
          <h1 className="break-words text-2xl font-bold tracking-tight sm:text-3xl">{documentContent.title}</h1>
          <p className="mt-2 text-sm text-slate-600">MealMentor · редакция от 28 декабря 2026 г.</p>
          <p className="mt-4 text-sm">
            Поддержка: <a href={"mailto:" + LEGAL_SUPPORT_EMAIL} className="break-all font-medium text-green-700 underline underline-offset-2">{LEGAL_SUPPORT_EMAIL}</a>
          </p>
          <div className="mt-8 space-y-7">
            {documentContent.sections.map((section) => (
              <section key={section.title} className="space-y-3">
                <h2 className="text-lg font-semibold leading-snug">{section.title}</h2>
                {section.paragraphs.map((paragraph) => (
                  <p key={paragraph} className="break-words text-sm leading-7 text-slate-700 sm:text-base">{paragraph}</p>
                ))}
              </section>
            ))}
          </div>
          {kind === "privacy" && (
            <p className="mt-6 text-sm leading-relaxed">
              <a className="text-green-700 underline underline-offset-2" href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noreferrer">Google API Services User Data Policy</a>
            </p>
          )}
        </article>
        <div className="mt-6"><LegalLinks /></div>
      </main>
    </div>
  );
}
