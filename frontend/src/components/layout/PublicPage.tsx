import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Moon, Sun } from "lucide-react";
import { IconButton, LoadingState, ErrorState, Panel } from "../ui";
import { useTheme } from "../ui/theme";

export function ThemeButton() {
  const { theme, toggleTheme } = useTheme();
  return <IconButton label={theme === "light" ? "Тёмная тема" : "Светлая тема"} onClick={toggleTheme}>
    {theme === "light" ? <Moon size={20} aria-hidden /> : <Sun size={20} aria-hidden />}
  </IconButton>;
}

export function PublicPage({ children, wide = false, back }: {
  children: ReactNode;
  wide?: boolean;
  back?: { to: string; label: string };
}) {
  return <div className="mm-public">
    <header className="flex items-center justify-between gap-2">
      <div className="flex items-center gap-2 font-bold">
        <img src="/icons/smallicon.png" width={32} height={32} alt="" />
        {back ? <Link to={back.to}>Meal Mentor</Link> : "Meal Mentor"}
      </div>
      <div className="flex items-center gap-1">
        {back && <Link className="mm-button mm-soft text-sm" to={back.to}>{back.label}</Link>}
        <ThemeButton />
      </div>
    </header>
    <main className={wide ? "max-w-3xl" : "max-w-md"}>{children}</main>
  </div>;
}

export function RouteStatus({ title, error, action }: {
  title: string; error?: string | null; action?: ReactNode;
}) {
  return <PublicPage>
    <Panel>
      {error ? <ErrorState title={title} detail={error} action={action} /> : <LoadingState title={title} />}
    </Panel>
  </PublicPage>;
}

export function SignInStatus({ provider, error }: { provider: string; error: string | null }) {
  return <RouteStatus title={error ? "Вход через " + provider : "Завершаем вход через " + provider + "…"}
    error={error} action={<Link className="mm-button mm-soft" to="/login" replace>Вернуться ко входу</Link>} />;
}
