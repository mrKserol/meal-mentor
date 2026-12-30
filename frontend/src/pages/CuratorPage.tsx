import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { Link } from "react-router-dom";
import { Roster, type RosterPhase } from "../components/curator/Roster";
import { Button, Panel } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

function CuratorCode({ code }: {code: string}) {
  const [status, setStatus] = useState<"idle" | "copied" | "manual">("idle");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (status !== "copied") return;
    const timer = setTimeout(() => setStatus("idle"), 3000);
    return () => clearTimeout(timer);
  }, [status]);
  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setStatus("copied");
    } catch {
      input.current?.focus();
      input.current?.select();
      setStatus("manual");
    }
  }
  return <Panel className="coach-code">
    <h2>Ваш код</h2>
    <div className="my-3 flex flex-wrap items-center gap-2">
      <input ref={input} readOnly aria-label="Ваш код куратора" value={code} onFocus={e => e.currentTarget.select()}/>
      <Button onClick={copy} variant="soft" aria-live="polite">
        {status === "copied" ? <><Check size={18}/>Скопировано</> : <><Copy size={18}/>Скопировать</>}
      </Button>
    </div>
    {status === "manual" && <p role="status">Код выделен. Скопируйте его вручную.</p>}
    <p>Передайте код подопечному. В разделе «Мои кураторы» он проверит ваше имя и подтвердит доступ к дневнику.</p>
  </Panel>;
}

export function CuratorPage() {
  const { user } = useAuth();
  const [phase, setPhase] = useState<RosterPhase>("loading");
  return <div className="journal coach">
    <header className="coach-heading">
      <div>
        <h1>Кабинет куратора</h1>
        <p className="text-sm text-mm-muted">Дневники доступны с согласия владельцев</p>
      </div>
      <Link to="/onboarding/profile" className="mm-button mm-soft">Мой профиль</Link>
    </header>
    <div className="coach-home">
      <Roster onPhase={setPhase}/>
      {phase === "ready" && user?.curator_code && <CuratorCode key={user.curator_code} code={user.curator_code}/>}
    </div>
  </div>;
}
