import { useEffect } from "react";
import { PublicPage } from "../components/layout/PublicPage";
import { Panel } from "../components/ui";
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
    <PublicPage wide back={isAuthenticated ? { to: "/dashboard", label: "В приложение" } : { to: "/login", label: "Войти" }}>
      <Panel>
        <article>
          <h1>{documentContent.title}</h1>
          <p className="mt-2 text-sm text-slate-600">MealMentor · редакция от 28 декабря 2026 г.</p>
          <p className="mt-4 text-sm">
            Поддержка: <a href={"mailto:" + LEGAL_SUPPORT_EMAIL} className="break-all font-medium text-primary underline underline-offset-2">{LEGAL_SUPPORT_EMAIL}</a>
          </p>
          <div className="mt-8 space-y-7">
            {documentContent.sections.map((section) => (
              <section key={section.title} className="space-y-3">
                <h2 className="text-lg font-semibold leading-snug">{section.title}</h2>
                {section.paragraphs.map((paragraph) => (
                  <p key={paragraph} className="break-words text-base leading-7">{paragraph}</p>
                ))}
              </section>
            ))}
          </div>
          {kind === "privacy" && (
            <p className="mt-6 text-sm leading-relaxed">
              <a className="text-primary underline underline-offset-2" href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noreferrer">Google API Services User Data Policy</a>
            </p>
          )}
        </article>
        <div className="mt-6"><LegalLinks /></div>
      </Panel>
    </PublicPage>
  );
}
