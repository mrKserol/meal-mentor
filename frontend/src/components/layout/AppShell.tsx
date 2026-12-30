import { useCallback, useState, type ReactNode } from "react";

import { AddMealOpenProvider } from "../../context/AddMealContext";
import type { AppNavItem } from "./appNav";
import { AddMealModal } from "./AddMealModal";
import { AppNavigation } from "./AppNavigation";
import { AppTopBar } from "./AppTopBar";
import { CompositionLabelModal } from "./CompositionLabelModal";

export type AppShellActions = {
  openAddMeal: () => void;
  /** Открыть «Добавить приём» с записью на выбранный календарный день (дата + текущее время). */
  openAddMealForDate: (dateYmd: string) => void;
};

type AppShellChildren = ReactNode | ((actions: AppShellActions) => ReactNode);

interface AppShellProps {
  activeNav: AppNavItem;
  avatarFallback: string;
  onLogout: () => void | Promise<void>;
  /** Вызывается после успешного сохранения приёма пищи (обновление дневника и т.п.). */
  onMealSaved?: () => void;
  /** Show the compact add action on small screens. */
  showMobileFab?: boolean;
  children: AppShellChildren;
}

export function AppShell({
  activeNav,
  avatarFallback,
  onLogout,
  onMealSaved,
  showMobileFab = true,
  children,
}: AppShellProps) {
  const [addMealOpen, setAddMealOpen] = useState(false);
  const [mealLocalDate, setMealLocalDate] = useState<string | null>(null);
  const openAddMeal = useCallback(() => {
    setMealLocalDate(null);
    setAddMealOpen(true);
  }, []);
  const openAddMealForDate = useCallback((dateYmd: string) => {
    setMealLocalDate(dateYmd);
    setAddMealOpen(true);
  }, []);
  const closeAddMeal = useCallback(() => {
    setAddMealOpen(false);
    setMealLocalDate(null);
  }, []);

  const renderChildren = () => {
    if (typeof children === "function") {
      return (children as (actions: AppShellActions) => ReactNode)({ openAddMeal, openAddMealForDate });
    }
    return children;
  };

  const [compositionOpen, setCompositionOpen] = useState(false);
  const openComposition = useCallback(() => setCompositionOpen(true), []);
  const closeComposition = useCallback(() => setCompositionOpen(false), []);

  const workspace = activeNav === "curator" || activeNav === "admin";
  return (
    <div className="mm-shell">
      <a className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-[calc(env(safe-area-inset-top)+12px)] focus:z-[60] focus:bg-mm-paper focus:p-3"
        href="#main-content">К содержимому</a>
      <AppTopBar avatarFallback={avatarFallback} onLogout={onLogout}
        onNewMeal={showMobileFab && !workspace ? openAddMeal : undefined} />
      <AppNavigation activeItem={activeNav} onNewMeal={openAddMeal} onCompositionClick={openComposition} />
      <main id="main-content" className="mm-main" tabIndex={-1}>
        {workspace ? renderChildren() : (
          <AddMealOpenProvider onOpen={openAddMeal}>{renderChildren()}</AddMealOpenProvider>
        )}
      </main>

      {!workspace && <>
        <CompositionLabelModal open={compositionOpen} onClose={closeComposition} />
        <AddMealModal
          open={addMealOpen}
          onClose={closeAddMeal}
          onMealSaved={onMealSaved}
          mealLocalDate={mealLocalDate}
        />
      </>}
    </div>
  );
}
