import { authClient } from "../api/authApi";
import axios from "axios";
import { Button, IconButton, LoadingState, Panel } from "../components/ui";
import { ConfirmDialog } from "../components/ui/Dialog";
import { tokenSubject } from "../api/sessionTokens";
import { Send, Trash2, Lightbulb } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import {
  acceptAiChatDisclaimer,
  getAiChatBootstrap,
  getAiChatLimits,
  getAiChatMessagesPage,
  sendAiChatMessage,
  type AiChatLimitsResponse,
  type AiChatMessage,
} from "../api/aiChatApi";
import MessageMarkdown from "../components/ai-chat/MessageMarkdown";
import { subscriptionOptionUrl } from "../utils/addons";
import { AppShell } from "../components/layout/AppShell";
import { useAuth } from "../hooks/useAuth";

const quickCommands = [
  "Проанализируй мой рацион",
  "Как мне добрать белок?",
  "Почему у меня перебор по жирам?",
];

const INPUT_LIMIT = 2000;

function errorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error) && error.response?.data?.detail != null) {
    return String(error.response.data.detail);
  }
  return fallback;
}

export function AiChatPage() {
  const { getAccessToken } = useAuth();
  const account = tokenSubject(getAccessToken());
  return <Chat key={account} draftKey={account ? "mealmentor:chat-draft:" + account : null}/>;
}

function Chat({draftKey}: {draftKey: string | null}) {
  const navigate = useNavigate();
  const { user, validateSession, getAccessToken, logout } = useAuth();
  const [messages, setMessages] = useState<AiChatMessage[]>([]);
  const [input, setInput] = useState(() => {
    try { return draftKey ? sessionStorage.getItem(draftKey) ?? "" : ""; } catch { return ""; }
  });
  useEffect(() => {
    if (!draftKey) return;
    try {
      if (input) sessionStorage.setItem(draftKey, input);
      else sessionStorage.removeItem(draftKey);
    } catch { /* Input remains available in memory when storage is disabled. */ }
  }, [input, draftKey]);
  const [offline, setOffline] = useState(!navigator.onLine);
  const [confirm, setConfirm] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [suggestions, setSuggestions] = useState(false);
  const editor = useRef<HTMLTextAreaElement>(null);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const network = () => setOffline(!navigator.onLine);
    const viewport = window.visualViewport;
    const resize = () => {
      if (viewport) root.current?.style.setProperty("--chat-height", viewport.height + "px");
    };
    resize();
    viewport?.addEventListener("resize", resize);
    window.addEventListener("online", network);
    window.addEventListener("offline", network);
    return () => {
      viewport?.removeEventListener("resize", resize);
      window.removeEventListener("online", network);
      window.removeEventListener("offline", network);
    };
  }, []);
  const [isLoading, setIsLoading] = useState(true);
  const [isSending, setIsSending] = useState(false);
  const [bootstrapFailed, setBootstrapFailed] = useState(false);
  const [disclaimerRequired, setDisclaimerRequired] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [limits, setLimits] = useState<AiChatLimitsResponse | null>(null);
  const [accessMessage, setAccessMessage] = useState<string | null>(null);
  const [oldestMessageId, setOldestMessageId] = useState<number | null>(null);
  const [hasMoreMessages, setHasMoreMessages] = useState(false);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const messagesContainerRef = useRef<HTMLDivElement | null>(null);

  const shouldScrollToBottomRef = useRef(false);

  const avatarFallback = useMemo(() => {
    return user?.first_name?.trim()?.[0] ?? user?.username?.trim()?.[0] ?? user?.email?.trim()?.[0] ?? "U";
  }, [user]);

  const newReply = useRef(false);
  const scrollToBottom = useCallback((behavior: ScrollBehavior = "smooth") => {
    requestAnimationFrame(() => {
      const box = messagesContainerRef.current;
      if (box && newReply.current) {
        newReply.current = false;
        const reply = box.querySelector("article:last-of-type");
        if (reply && reply.clientHeight > box.clientHeight) {
          box.scrollTop += reply.getBoundingClientRect().top - box.getBoundingClientRect().top - 12;
          return;
        }
      }
      if (box) box.scrollTo({top: box.scrollHeight, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : behavior});
    });
  }, []);

  const bootstrap = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    setBootstrapFailed(false);
    setAccessMessage(null);
    setLimits(null);
    try {
      const ok = await validateSession();
      if (!ok) {
        navigate("/login", { replace: true });
        return;
      }
      const token = getAccessToken();
      if (!token) {
        navigate("/login", { replace: true });
        return;
      }
      const data = await getAiChatBootstrap(token);
      setDisclaimerRequired(data.disclaimer_required);
      shouldScrollToBottomRef.current = true;
      setMessages(data.messages);
      setOldestMessageId(data.oldest_message_id);
      setHasMoreMessages(data.has_more_messages);
      if (!data.disclaimer_required) {
        const nextLimits = await getAiChatLimits(token);
        setLimits(nextLimits);
        if (!nextLimits.enabled) {
          setAccessMessage("ИИ-чат недоступен на вашем тарифе.");
        } else if (nextLimits.remaining_today === 0) {
          setAccessMessage("Дневной лимит сообщений в ИИ-чате исчерпан. Лимит обновится завтра.");
        }
      }
    } catch (err) {
      const message = errorMessage(err, "Не удалось загрузить чат. Обновите страницу или попробуйте позже.");
      if (axios.isAxiosError(err) && err.response?.status === 403) {
        setDisclaimerRequired(false);
        setAccessMessage(message);
        setMessages([]);
        setOldestMessageId(null);
        setHasMoreMessages(false);
      } else {
        setBootstrapFailed(true);
        setError(message);
      }
    } finally {
      setIsLoading(false);
    }
  }, [getAccessToken, navigate, validateSession]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    const prevBodyOverflow = document.body.style.overflow;
    const prevBodyOverscroll = document.body.style.overscrollBehavior;
    const prevHtmlOverscroll = document.documentElement.style.overscrollBehavior;

    document.body.style.overflow = "hidden";
    document.body.style.overscrollBehavior = "none";
    document.documentElement.style.overscrollBehavior = "none";

    return () => {
      document.body.style.overflow = prevBodyOverflow;
      document.body.style.overscrollBehavior = prevBodyOverscroll;
      document.documentElement.style.overscrollBehavior = prevHtmlOverscroll;
    };
  }, []);

  useEffect(() => {
    if (!shouldScrollToBottomRef.current) return;
    if (isLoading || disclaimerRequired || (accessMessage && limits?.enabled === false)) return;
    shouldScrollToBottomRef.current = false;
    scrollToBottom("auto");
  }, [accessMessage, disclaimerRequired, isLoading, limits?.enabled, messages, scrollToBottom]);

  const handleLogout = useCallback(async () => {
    await logout();
    navigate("/login", { replace: true });
  }, [logout, navigate]);

  const handleAcceptDisclaimer = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const ok = await validateSession();
      if (!ok) {
        navigate("/login", { replace: true });
        return;
      }
      const token = getAccessToken();
      if (!token) {
        navigate("/login", { replace: true });
        return;
      }
      await acceptAiChatDisclaimer(token);
      await bootstrap();
    } catch (err) {
      setError(errorMessage(err, "Не удалось сохранить согласие. Попробуйте ещё раз."));
    } finally {
      setIsLoading(false);
    }
  }, [bootstrap, getAccessToken, navigate, validateSession]);

  const handleSend = useCallback(async () => {
    const text = input.trim();
    if (!text || offline || deleting || isSending || accessMessage || limits?.enabled === false || limits?.remaining_today === 0) return;
    setIsSending(true);
    setSuggestions(false);
    scrollToBottom("auto");
    setError(null);
    try {
      const ok = await validateSession();
      if (!ok) {
        navigate("/login", { replace: true });
        return;
      }
      const token = getAccessToken();
      if (!token) {
        navigate("/login", { replace: true });
        return;
      }
      const data = await sendAiChatMessage(token, text);
      // A response may arrive after navigation, when the input effect no longer runs.
      try {
        if (draftKey && sessionStorage.getItem(draftKey) === input) sessionStorage.removeItem(draftKey);
      } catch { /* Storage is optional. */ }
      newReply.current = true;
      shouldScrollToBottomRef.current = true;
      setMessages((prev) => [...prev, ...[data.user_message, data.assistant_message]
        .filter(message => !prev.some(old => old.id === message.id))]);
      setInput("");
      const nextLimits = await getAiChatLimits(token).catch(() => null);
      if (!nextLimits) {
        setLimits(null);
        setError("Ответ получен. Не удалось обновить лимит.");
        return;
      }
      setLimits(nextLimits);
      if (!nextLimits.enabled) setAccessMessage("ИИ-чат недоступен на вашем тарифе.");
      else if (nextLimits.remaining_today === 0) {
        setAccessMessage("Дневной лимит сообщений в ИИ-чате исчерпан. Лимит обновится завтра.");
      }
    } catch (err) {
      const message = errorMessage(err, "Ответ не получен. Повторите отправку, когда связь восстановится.");
      setLimits(null);
      if (axios.isAxiosError(err) && [403,429].includes(err.response?.status ?? 0)) {
        setAccessMessage(message);
      } else {
        setError(message);
      }
    } finally {
      setIsSending(false);
    }
  }, [draftKey, offline, deleting, scrollToBottom, accessMessage, getAccessToken, input, isSending, limits?.enabled, limits?.remaining_today, navigate, validateSession]);

  const loadOlderMessages = useCallback(async () => {
    if (!hasMoreMessages || isLoadingOlder || !oldestMessageId) return;
    const token = getAccessToken();
    if (!token) return;

    const container = messagesContainerRef.current;
    const previousScrollHeight = container?.scrollHeight ?? 0;
    const previousScrollTop = container?.scrollTop ?? 0;

    setIsLoadingOlder(true);
    try {
      const page = await getAiChatMessagesPage(token, oldestMessageId, 10);
      setMessages((prev) => {
        const existingIds = new Set(prev.map((message) => message.id));
        const newMessages = page.messages.filter((message) => !existingIds.has(message.id));
        return [...newMessages, ...prev];
      });
      setOldestMessageId(page.oldest_message_id);
      setHasMoreMessages(page.has_more);

      requestAnimationFrame(() => {
        const updatedContainer = messagesContainerRef.current;
        if (!updatedContainer) return;
        const newScrollHeight = updatedContainer.scrollHeight;
        updatedContainer.scrollTop = newScrollHeight - previousScrollHeight + previousScrollTop;
      });
    } catch (err) {
      setError(errorMessage(err, "Не удалось загрузить старые сообщения."));
    } finally {
      setIsLoadingOlder(false);
    }
  }, [getAccessToken, hasMoreMessages, isLoadingOlder, oldestMessageId]);

  async function clearHistory() {
    setDeleting(true);
    try {
      await authClient.delete("/api/ai-chat/messages", {headers: {Authorization: "Bearer " + getAccessToken()}});
      setMessages([]);
      setHasMoreMessages(false);
      setOldestMessageId(null);
      setError(null);
    } catch { setError("Не удалось удалить историю"); }
    finally { setDeleting(false); setConfirm(false); }
  }

  const locked = bootstrapFailed || Boolean(accessMessage) || limits?.enabled === false;
  const quota = limits?.enabled && limits.remaining_today != null
    ? "Осталось сегодня: " + limits.remaining_today + " с учётом общего лимита ИИ"
    : limits?.enabled && limits.remaining_today === null && limits.used_today != null
      ? "Сегодня отправлено: " + limits.used_today + " · без дневного лимита" : null;
  const commands = <div className="chat-commands">
    {quickCommands.map(command => <Button key={command} variant="soft" disabled={isSending}
      onClick={() => {setInput(command); setSuggestions(false); editor.current?.focus();}}>{command}</Button>)}
  </div>;

  return <AppShell activeNav="ai-chat" avatarFallback={avatarFallback} onLogout={handleLogout} showMobileFab={false}>
    <div ref={root} className="mm-chat">
      <header className="flex items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Чат с ИИ</h1>
          <p className="text-sm text-mm-muted">Анализ дневника питания</p>
        </div>
        {!!messages.length && <IconButton label="Удалить историю" onClick={() => setConfirm(true)}
          disabled={isSending || isLoadingOlder || offline || isLoading}><Trash2 size={19}/></IconButton>}
      </header>
      {isLoading ? <LoadingState title="Загружаем чат…"/> :
        disclaimerRequired ? <Panel className="overflow-y-auto">
          <h2 className="text-xl font-bold">Перед началом</h2>
              <div className="mt-4 space-y-3 text-sm leading-6 text-mm-muted">
                <p>
                  Meal-Mentor помогает анализировать дневник питания, замечать возможные паттерны и подсказывать общие
                  направления для улучшения рациона.
                </p>
                <p>
                  Ответы ИИ могут содержать ошибки и не являются медицинской консультацией, диагнозом или назначением
                  лечения.
                </p>
                <p>
                  По вопросам заболеваний, анализов, лекарств, добавок, резких изменений веса, беременности,
                  расстройств пищевого поведения или плохого самочувствия обратитесь к квалифицированному специалисту.
                </p>
              </div>

          {error && <p role="alert">{error}</p>}
          <Button className="mt-4" onClick={handleAcceptDisclaimer}>Я понимаю</Button>
        </Panel> :
        <section className="chat-panel">
          <div className="chat-thread" role="log" tabIndex={0} aria-label="История диалога" ref={messagesContainerRef}>
            {hasMoreMessages && <Button variant="quiet" className="mx-auto" busy={isLoadingOlder}
              onClick={loadOlderMessages}>Показать старые сообщения</Button>}
            {!messages.length && !locked && !error && <div className="my-auto text-center">
              <img src="/meal-mentor-mascot.png" alt="" className="mx-auto mb-4 h-20 w-20 object-contain"/>
              <h2 className="mb-4 text-xl font-bold">Что обсудим?</h2>{commands}
            </div>}
            {messages.map(message => <article key={message.id} className={message.role === "user" ? "chat-user" : "chat-answer"}>
              {message.role === "assistant" ? <>
                <div className="flex items-center gap-2 text-sm font-bold text-primary">
                  <img src="/meal-mentor-mascot.png" alt="" className="h-8 w-8 object-contain"/>Meal Mentor
                </div>
                <MessageMarkdown content={message.content}/>
              </> : <p className="whitespace-pre-wrap">{message.content}</p>}
            </article>)}
            {isSending && <p role="status" className="text-sm text-mm-muted">Meal Mentor готовит ответ…</p>}
          </div>
          <div className="chat-compose">
            {accessMessage && <div role="status">{accessMessage}
              {(limits?.enabled === false || limits?.remaining_today !== 0) && <Link className="mm-button mm-soft mt-2 w-full"
                to={subscriptionOptionUrl("ai_chat")} state={{canGoBack: true}}>Условия доступа к чату</Link>}
            </div>}
            {offline && <p role="status">Нет сети. Отправьте вопрос после подключения.</p>}
            {error && <div role="alert">{error}
              {!offline && (bootstrapFailed || !input) && <Button variant="quiet" onClick={bootstrap}>Обновить чат</Button>}
            </div>}
            {!locked && <>
              {suggestions && !!messages.length && commands}
              <div className="chat-entry">
                {!!messages.length && <IconButton label="Примеры вопросов" aria-expanded={suggestions}
                  onClick={() => setSuggestions(!suggestions)}><Lightbulb size={20}/></IconButton>}
                <textarea ref={editor} aria-label="Сообщение" value={input} rows={2} placeholder="Задайте вопрос…"
                  maxLength={INPUT_LIMIT} readOnly={isSending} onChange={e => setInput(e.target.value)}
                  onKeyDown={event => {
                    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                      event.preventDefault();
                      void handleSend();
                    }
                  }}/>
                <IconButton variant="primary" label="Отправить" disabled={!input.trim() || offline || isSending}
                  onClick={handleSend}><Send size={20}/></IconButton>
              </div>
            </>}
            <div className="flex justify-between gap-2 text-xs text-mm-muted">
              <span>{quota}</span>{!locked && <span>{input.length}/{INPUT_LIMIT}</span>}
            </div>
          </div>
        </section>}
      <p className="chat-care">Рекомендации носят информационный характер и не заменяют консультацию врача или диетолога</p>
      <ConfirmDialog open={confirm} onClose={() => setConfirm(false)} onConfirm={clearHistory} busy={deleting}
        title="Удалить историю чата?" destructive confirmLabel="Удалить" message="Все сообщения будут удалены."/>
    </div>
  </AppShell>;
}
