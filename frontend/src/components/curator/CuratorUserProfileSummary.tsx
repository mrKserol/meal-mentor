import { useState } from "react";
import type { CuratorUserProfile } from "../../api/curatorApi";
import type { NutritionTarget } from "../../types/auth";
import { ageYearsFromBirthDate, formatWeightKgRu, getActivityLevelLabel, getGoalLabel } from "../../utils/profileLabels";
import { Disclosure, Panel } from "../ui";

export function CuratorUserProfileSummary({ profile, target }: {
  profile: CuratorUserProfile;
  target: NutritionTarget | null;
}) {
  const [expanded] = useState(() => typeof window !== "undefined" && window.matchMedia("(min-width: 900px)").matches);
  const facts = [
    ["Дата рождения", profile.birth_date?.split("-").reverse().join(".")],
    ["Возраст", ageYearsFromBirthDate(profile.birth_date)],
    ["Рост", profile.height_cm != null ? profile.height_cm + " см" : null],
    ["Вес", formatWeightKgRu(profile.weight_kg)],
    ["Желаемый вес", formatWeightKgRu(profile.target_weight_kg)],
    ["Активность", getActivityLevelLabel(profile.activity_level)],
    ["Цель", getGoalLabel(target?.goal)],
    ["Дневная цель", target?.target_calories != null ? Math.round(target.target_calories) + " ккал" : null],
  ];
  return <Panel className="coach-profile">
    <Disclosure summary="Данные и цели" open={expanded}>
      <dl>{facts.map(([name,value]) => <div key={name}>
        <dt>{name}</dt><dd>{value ?? "–"}</dd>
      </div>)}</dl>
    </Disclosure>
  </Panel>;
}
