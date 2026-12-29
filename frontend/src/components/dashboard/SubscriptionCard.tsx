import { Star } from "lucide-react";
import { Link } from "react-router-dom";

import { subscriptionIsFree } from "../../utils/profileLabels";

interface SubscriptionCardProps {
  subscriptionStatus?: string | null;
  planCode?: string;
}

export function SubscriptionCard({ subscriptionStatus, planCode }: SubscriptionCardProps) {
  const isFree = subscriptionIsFree(planCode ?? subscriptionStatus);

  return (
    <section className="rounded-xl bg-inverse-surface p-6 text-inverse-on-surface shadow-lg">
      <h3 className="mb-3 flex items-center gap-2 font-h3 text-h3">
        <Star className="h-6 w-6 text-primary-container" aria-hidden />
        Подписка
      </h3>
      <p className="mb-4 text-body-md">Текущий тариф: <strong>{subscriptionStatus || "Бесплатный"}</strong></p>
      <Link
        to={isFree ? "/subscription?tab=plans" : "/subscription"}
        state={{ canGoBack: true }}
        className="flex min-h-11 w-full items-center justify-center rounded-lg bg-primary-container px-4 py-3 text-center font-bold text-on-primary hover:brightness-105"
      >
        {isFree ? "Выбрать тариф" : "Управлять подпиской"}
      </Link>
    </section>
  );
}
