import { Bell, Bug, Moon, Plus, Sun, ChevronDown, ClipboardList, FileText, HelpCircle, LogOut, MessageCircle, Shield, User, UserRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { IconButton } from "../ui";
import { useTheme } from "../ui/theme";
import { useAuth } from "../../hooks/useAuth";
import { LEGAL_SUPPORT_EMAIL } from "../legal/legalDocuments";

interface AppTopBarProps {
  title?: string;
  onNewMeal?: () => void;
  avatarFallback: string;
  onLogout: () => void | Promise<void>;
}

export function AppTopBar({ title = "Meal Mentor", avatarFallback, onLogout, onNewMeal }: AppTopBarProps) {
  const navigate = useNavigate();
  const { theme, toggleTheme } = useTheme();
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
        <div>{title}<small>может делать ошибки</small></div>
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
        <IconButton label={theme === "light" ? "Тёмная тема" : "Светлая тема"} onClick={toggleTheme}>
          {theme === "light" ? <Moon size={20} aria-hidden /> : <Sun size={20} aria-hidden />}
        </IconButton>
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
              <button
                type="button"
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
