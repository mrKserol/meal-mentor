import { BarChart3, CalendarDays, LayoutDashboard, MessageCircle, Plus, UserRound, UsersRound, Shield } from "lucide-react";
import { NavLink } from "react-router-dom";
import { Button } from "../ui";
import type { AppNavItem } from "./appNav";

const items = [
  { id: "home", to: "/dashboard", title: "Главная", Icon: LayoutDashboard },
  { id: "diary", to: "/diary", title: "Дневник", Icon: CalendarDays },
  { id: "composition", title: "Состав", Icon: BarChart3 },
  { id: "ai-chat", to: "/ai-chat", title: "Чат", Icon: MessageCircle },
  { id: "profile", to: "/onboarding/profile", title: "Профиль", Icon: UserRound },
] as const;

type Props = {
  activeItem: AppNavItem;
  onNewMeal: () => void;
  onCompositionClick: () => void;
};

export function AppNavigation({ activeItem, onNewMeal, onCompositionClick }: Props) {
  return (
    <nav className="mm-nav" aria-label="Основная навигация">
      {items.map(item => {
        const { id, title, Icon } = item;
        const content = <><Icon size={21} aria-hidden />{title}</>;
        if (id === "composition" && activeItem === "admin") {
          return <NavLink key="admin" className="mm-nav-item" to="/admin">
            <Shield size={21} aria-hidden />Админ
          </NavLink>;
        }
        if (id === "composition" && activeItem === "curator") {
          return <NavLink key="curator" className="mm-nav-item" to="/curator">
            <UsersRound size={21} aria-hidden />Кабинет
          </NavLink>;
        }
        return id === "composition" ? (
          <button key={id} type="button" className="mm-nav-item" title="Проверить состав по этикетке"
            aria-haspopup="dialog" onClick={onCompositionClick}>{content}</button>
        ) : (
          <NavLink key={id} to={item.to} className="mm-nav-item"
            aria-label={id === "ai-chat" ? "Чат с ИИ" : undefined}
            data-section={(activeItem === id && id !== "home") || undefined}>
            {content}
          </NavLink>
        );
      })}
      {activeItem !== "curator" && activeItem !== "admin" && <Button className="mm-new-meal" onClick={onNewMeal} aria-haspopup="dialog">
        <Plus size={20} aria-hidden />Запись
      </Button>}
    </nav>
  );
}
