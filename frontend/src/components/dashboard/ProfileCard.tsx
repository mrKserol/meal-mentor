import { Link } from "react-router-dom";
import { Panel } from "../ui";

import type { User as UserType } from "../../types/auth";

import { getActivityLevelLabel, getGoalLabel } from "../../utils/profileLabels";

interface ProfileCardProps {
  user: UserType | null;
}

function formatWeightKg(value?: number | null): string {
  if (value == null || Number.isNaN(Number(value))) {
    return "Не указано";
  }
  const n = Number(value);
  return `${Number.isInteger(n) ? n : n.toFixed(1)} кг`;
}

export function ProfileCard({ user }: ProfileCardProps) {
  const displayName =
    user?.first_name?.trim() || user?.username?.trim() || user?.email?.trim()?.split("@")[0] || "Профиль";

  return (
    <Panel className="day-extra">
      <div className="flex flex-wrap items-center justify-between">
        <h2>Мой профиль</h2>
        <Link className="inline-flex min-h-11 items-center text-sm font-bold text-primary" to="/onboarding/profile">Открыть</Link>
      </div>
      {[
        ["Имя", displayName],
        ["Текущий вес", formatWeightKg(user?.weight_kg)],
        ["Целевой вес", formatWeightKg(user?.target_weight_kg)],
        ["Цель", getGoalLabel(user?.goal)],
        ["Активность", getActivityLevelLabel(user?.activity_level)],
      ].map(([label, value]) => <div key={label} className="day-fact">{label}<b>{value}</b></div>)}
    </Panel>
  );
}
