import { Link } from "react-router-dom";
import { subscriptionOptionUrl } from "../../utils/addons";
import { useState } from "react";
import { Pill } from "lucide-react";

import { useAuth } from "../../hooks/useAuth";
import { AdditivesListModal } from "./AdditivesListModal";
import { CreateAdditiveModal } from "./CreateAdditiveModal";

export function AdditivesProfileBlock() {
  const { getAccessToken, user } = useAuth();
  const token = getAccessToken();
  const [createOpen, setCreateOpen] = useState(false);
  const [listOpen, setListOpen] = useState(false);
  const [notice, setNotice] = useState("");

  if (!token) return null;

  const bump = () => setNotice("Список обновлён");

  return (
    <div id="additives" className="scroll-mt-24">
      <div className="mm-panel">
        <div className="mb-4 flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-mm-soft">
            <Pill className="h-6 w-6 text-primary" aria-hidden />
          </div>
          <div>
            <h2 className="text-mm-ink">Мои добавки</h2>
            <p className="text-sm text-mm-muted">Добавки, которые можно быстро отмечать в дневнике.</p>
          </div>
        </div>
        <div className="flex flex-col gap-2">
          {user?.additives_enabled ? (
            <button type="button" onClick={() => setCreateOpen(true)}
              className="mm-button mm-primary">Создать добавку</button>
          ) : (
            <Link to={subscriptionOptionUrl("additives")} state={{ canGoBack: true }}
              className="mm-button mm-primary">
              {user?.options?.find(option => option.code === "additives")?.eligible ? "Подключить добавки" : "Условия доступа к добавкам"}
            </Link>
          )}
          <button
            type="button"
            onClick={() => setListOpen(true)}
            className="mm-button mm-soft"
          >
            Посмотреть все
          </button>
        </div>
        {notice && <p role="status" className="mt-2 text-sm text-mm-muted">{notice}</p>}
      </div>

      <CreateAdditiveModal
        open={createOpen}
        accessToken={token}
        onClose={() => setCreateOpen(false)}
        onSaved={bump}
      />
      <AdditivesListModal
        key={user?.id}
        editable={user?.additives_enabled}
        open={listOpen}
        accessToken={token}
        onClose={() => setListOpen(false)}
        onChanged={bump}
      />
    </div>
  );
}
