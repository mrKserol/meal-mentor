import { Bell, Bug, Plus, ChevronDown, ClipboardList, FileText, HelpCircle, LogOut, MessageCircle, Shield, User, UserRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { IconButton } from "../ui";
import { ThemeButton } from "./PublicPage";
import { useAuth } from "../../hooks/useAuth";
import { LEGAL_SUPPORT_EMAIL } from "../legal/legalDocuments";

interface AppTopBarProps {
  title?: string;
  onNewMeal?: () => void;
  avatarFallback: string;
  onLogout: () => void | Promise<void>;
}

export function AppTopBar({ title = "Meal Mentor", avatarFallback, onLogout, onNewMeal }: AppTopBarProps) {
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

    const handleFocus = (event: FocusEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setOpenMenu(null);
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpenMenu(null);
        (openMenu === "help" ? helpButtonRef : profileButtonRef).current?.focus();
      }
    };

    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("focusin", handleFocus);
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("focusin", handleFocus);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [openMenu]);

  return (
    <header className="mm-top">
      <div className="mm-brand">
        <img src="/icons/smallicon.png" alt="" width={32} height={32} />
        <div>{title}<small>не заменяет медицинскую консультацию</small></div>
      </div>
      <div ref={menuRef} className="relative flex shrink-0 items-center sm:gap-1">
        {onNewMeal && (
          <IconButton className="mm-add lg:hidden" label="Добавить прием пищи" variant="primary"
            aria-haspopup="dialog" onClick={onNewMeal}>
            <Plus size={21} aria-hidden />
          </IconButton>
        )}
        <IconButton className="hidden sm:inline-flex" label="Уведомления (скоро)" disabled>
          <Bell size={20} aria-hidden />
        </IconButton>
        <ThemeButton />
        <IconButton ref={helpButtonRef} label="Помощь и информация"
          aria-expanded={helpMenuOpen}
          aria-controls={helpMenuOpen ? "app-help-menu" : undefined}
          onClick={() => setOpenMenu((prev) => prev === "help" ? null : "help")}>
          <HelpCircle size={20} aria-hidden />
        </IconButton>

        {helpMenuOpen ? (
          <section
            id="app-help-menu"
            aria-label="Помощь и информация"
            className="mm-menu"
          >
            <h2 className="px-4 pb-1 pt-2 text-sm font-bold text-primary">Поддержка</h2>
            <a
              href={`mailto:${LEGAL_SUPPORT_EMAIL}?subject=${encodeURIComponent("Вопрос о MealMentor")}`}
              onClick={closeMenu}
              className="flex min-h-11 w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-mm-ink transition hover:bg-mm-soft"
            >
              <MessageCircle className="h-4 w-4 shrink-0 text-mm-muted" aria-hidden />
              Задать вопрос
            </a>
            <a
              href={`mailto:${LEGAL_SUPPORT_EMAIL}?subject=${encodeURIComponent("Ошибка в MealMentor")}`}
              onClick={closeMenu}
              className="flex min-h-11 w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-mm-ink transition hover:bg-mm-soft"
            >
              <Bug className="h-4 w-4 shrink-0 text-mm-muted" aria-hidden />
              Сообщить об ошибке
            </a>
            <div className="mt-2 border-t border-slate-100 pt-2">
              <h2 className="px-4 pb-1 text-sm font-bold text-primary">О сервисе</h2>
              {[
                ["/privacy", "Политика конфиденциальности"],
                ["/terms", "Условия использования"],
                ["/disclaimer", "Дисклеймер"],
              ].map(([path, label]) => (
                <Link key={path} to={path} onClick={closeMenu}
                  className="flex items-center gap-3 px-4 py-2.5 text-sm font-medium hover:bg-surface">
                  <FileText className="h-4 w-4 shrink-0 text-primary" aria-hidden />
                  {label}
                </Link>
              ))}
            </div>
          </section>
        ) : null}

        <div className="relative">
          <button
            ref={profileButtonRef}
            type="button"
            onClick={() => setOpenMenu((prev) => prev === "profile" ? null : "profile")}
            className="flex min-h-11 min-w-11 items-center justify-center gap-1 rounded-full text-sm font-bold text-mm-accent hover:bg-mm-soft"
            title="Профиль"
            aria-label="Открыть меню профиля"
            aria-expanded={profileMenuOpen}
            aria-controls={profileMenuOpen ? "app-profile-menu" : undefined}
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-mm-soft">
              {letter === "?" ? <User className="h-4 w-4" aria-hidden /> : letter}
            </span>
            <ChevronDown className="hidden h-4 w-4 sm:block" aria-hidden />
          </button>

          {profileMenuOpen ? (
            <div
              id="app-profile-menu"
              className="mm-menu"
            >
              <Link to="/onboarding/profile" onClick={closeMenu}
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-mm-ink transition hover:bg-mm-soft"
              >
                <UserRound className="h-4 w-4 shrink-0 text-mm-muted" aria-hidden />
                Мой профиль
              </Link>

              <Link to="/subscription" state={{ canGoBack: true }} onClick={closeMenu}
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-mm-ink hover:bg-mm-soft"
              >
                <FileText className="h-4 w-4 shrink-0 text-mm-muted" aria-hidden />
                Тарифы и опции
              </Link>

              {isAdmin ? (
                <Link to="/admin" onClick={closeMenu}
                  className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-mm-ink transition hover:bg-mm-soft"
                >
                  <Shield className="h-4 w-4 shrink-0 text-mm-muted" aria-hidden />
                  Администратор
                </Link>
              ) : null}

              {isCuratorModeAvailable ? (
                <Link to="/curator" onClick={closeMenu}
                  className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-mm-ink transition hover:bg-mm-soft"
                >
                  <ClipboardList className="h-4 w-4 shrink-0 text-mm-muted" aria-hidden />
                  Режим куратора
                </Link>
              ) : null}

              <button
                type="button"
                onClick={() => {
                  setOpenMenu(null);
                  void onLogout();
                }}
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm font-medium text-mm-danger transition hover:bg-surface"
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
