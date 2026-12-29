import { Bell, Bug, ChevronDown, ClipboardList, FileText, HelpCircle, LogOut, MessageCircle, Shield, User, UserRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth";
import { LEGAL_SUPPORT_EMAIL } from "../legal/legalDocuments";

interface AppTopBarProps {
  title?: string;
  avatarFallback: string;
  onLogout: () => void | Promise<void>;
}

export function AppTopBar({ title = "Meal Mentor", avatarFallback, onLogout }: AppTopBarProps) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [openMenu, setOpenMenu] = useState<"profile" | "help" | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const helpButtonRef = useRef<HTMLButtonElement>(null);
  const profileButtonRef = useRef<HTMLButtonElement>(null);
  const profileMenuOpen = openMenu === "profile";
  const helpMenuOpen = openMenu === "help";
  const closeMenu = () => setOpenMenu(null);
  const letter = avatarFallback.trim().slice(0, 1).toUpperCase() || "?";
  const isAdmin = user?.role === "admin";
  const isCuratorModeAvailable = user?.curator_enabled;

  useEffect(() => {
    if (!openMenu) return;

    const handlePointerDown = (event: PointerEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) {
        setOpenMenu(null);
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpenMenu(null);
        (openMenu === "help" ? helpButtonRef : profileButtonRef).current?.focus();
      }
    };

    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [openMenu]);

  return (
    <header className="fixed left-0 right-0 top-0 z-50 flex w-full items-center justify-between border-b border-slate-200 bg-white/90 h-14 px-4 shadow-sm backdrop-blur-md sm:px-6">
      <div className="flex min-w-0 items-center gap-2 sm:gap-3">
        <img
          src="/icons/smallicon.png"
          alt=""
          className="h-8 w-8 shrink-0 object-contain"
          width={32}
          height={32}
          aria-hidden
        />
        <div className="min-w-0">
          <h1 className="truncate text-lg font-bold leading-5 tracking-tight text-green-600 sm:text-xl sm:leading-6">{title}</h1>
          <p className="text-xs leading-4 text-slate-600">может делать ошибки</p>
        </div>
      </div>

      <div ref={menuRef} className="relative flex shrink-0 items-center gap-1 sm:gap-2">
        <button
          type="button"
          className="hidden rounded-full p-2 text-slate-500 transition-colors hover:bg-slate-100 min-[360px]:inline-flex"
          aria-label="Уведомления (скоро)"
          disabled
        >
          <Bell className="h-5 w-5 opacity-60" aria-hidden />
        </button>

        <button
          ref={helpButtonRef}
          type="button"
          className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-green-600 ${helpMenuOpen ? "bg-green-50 text-green-700" : "text-slate-600 hover:bg-slate-100"}`}
          aria-label="Помощь и информация"
          title="Помощь и информация"
          aria-expanded={helpMenuOpen}
          aria-controls={helpMenuOpen ? "app-help-menu" : undefined}
          onClick={() => setOpenMenu((prev) => prev === "help" ? null : "help")}
        >
          <HelpCircle className="h-5 w-5" aria-hidden />
        </button>

        {helpMenuOpen ? (
          <section
            id="app-help-menu"
            aria-label="Помощь и информация"
            className="absolute right-0 top-full mt-2 w-72 max-w-[calc(100vw-2rem)] max-h-[calc(100dvh-4.5rem)] overflow-y-auto rounded-xl border border-slate-200 bg-white py-2 shadow-lg shadow-slate-900/10"
          >
            <h2 className="px-4 pb-1 pt-2 text-xs font-semibold text-slate-500">Поддержка</h2>
            <a
              href={`mailto:${LEGAL_SUPPORT_EMAIL}?subject=${encodeURIComponent("Вопрос о MealMentor")}`}
              onClick={closeMenu}
              className="flex min-h-11 w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-50"
            >
              <MessageCircle className="h-4 w-4 shrink-0 text-slate-500" aria-hidden />
              Задать вопрос
            </a>
            <a
              href={`mailto:${LEGAL_SUPPORT_EMAIL}?subject=${encodeURIComponent("Ошибка в MealMentor")}`}
              onClick={closeMenu}
              className="flex min-h-11 w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-50"
            >
              <Bug className="h-4 w-4 shrink-0 text-slate-500" aria-hidden />
              Сообщить об ошибке
            </a>
            <div className="mt-2 border-t border-slate-100 pt-2">
              <h2 className="px-4 pb-1 text-xs font-semibold text-slate-500">О сервисе</h2>
              {[
                ["/privacy", "Политика конфиденциальности"],
                ["/terms", "Условия использования"],
                ["/disclaimer", "Дисклеймер"],
              ].map(([path, label]) => (
                <button
                  key={path}
                  type="button"
                  onClick={() => {
                    closeMenu();
                    navigate(path);
                  }}
                  className="flex min-h-11 w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-50"
                >
                  <FileText className="h-4 w-4 shrink-0 text-slate-500" aria-hidden />
                  {label}
                </button>
              ))}
            </div>
          </section>
        ) : null}

        <div className="relative ml-1">
          <button
            ref={profileButtonRef}
            type="button"
            onClick={() => setOpenMenu((prev) => prev === "profile" ? null : "profile")}
            className="flex items-center gap-1 rounded-full border border-green-200 bg-green-50 py-1 pl-1 pr-2 text-sm font-bold uppercase text-green-700 transition hover:bg-green-100"
            title="Профиль"
            aria-label="Открыть меню профиля"
            aria-expanded={profileMenuOpen}
            aria-haspopup="menu"
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-full border border-green-200 bg-white">
              {letter === "?" ? <User className="h-4 w-4" aria-hidden /> : letter}
            </span>
            <ChevronDown className="h-4 w-4" aria-hidden />
          </button>

          {profileMenuOpen ? (
            <div
              role="menu"
              className="absolute right-0 mt-2 w-48 max-h-[calc(100dvh-4.5rem)] overflow-y-auto rounded-xl border border-slate-200 bg-white py-2 shadow-lg shadow-slate-900/10"
            >
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpenMenu(null);
                  navigate("/onboarding/profile");
                }}
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-50"
              >
                <UserRound className="h-4 w-4 shrink-0 text-slate-500" aria-hidden />
                Мой профиль
              </button>

              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpenMenu(null);
                  navigate("/subscription", { state: { canGoBack: true } });
                }}
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                <FileText className="h-4 w-4 shrink-0 text-slate-500" aria-hidden />
                Тарифы и опции
              </button>

              {isAdmin ? (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setOpenMenu(null);
                    navigate("/admin");
                  }}
                  className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-50"
                >
                  <Shield className="h-4 w-4 shrink-0 text-slate-500" aria-hidden />
                  Администратор
                </button>
              ) : null}

              {isCuratorModeAvailable ? (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setOpenMenu(null);
                    navigate("/curator");
                  }}
                  className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-50"
                >
                  <ClipboardList className="h-4 w-4 shrink-0 text-slate-500" aria-hidden />
                  Режим куратора
                </button>
              ) : null}

              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpenMenu(null);
                  void onLogout();
                }}
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-red-600 transition hover:bg-red-50"
              >
                <LogOut className="h-4 w-4 shrink-0" aria-hidden />
                Выйти
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}
