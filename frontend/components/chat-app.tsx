"use client";

import { FormEvent, KeyboardEvent, useEffect, useLayoutEffect, useRef, useState } from "react";

import { AccountPanel } from "@/components/account-panel";
import { DecisionCard } from "@/components/decision-card";
import { AssistantMark, MessageLog, type LogEntry } from "@/components/message-log";
import { ThreadList } from "@/components/thread-list";
import { Button } from "@/components/ui/button";
import { getAccess, getAudit, getCatalog, getMemory, getReadyMessage, getThread, getThreads, getUsage, postChat, postResume, uploadDocument, wipeProfile } from "@/lib/api";
import type { AuditRow, Catalog, Decision, Lang, Pending, SavedThread, StreamEvent, ThreadState, Usage } from "@/lib/types";

let nextId = 1;

function userId(): string {
  const existing = localStorage.getItem("jobpilot-user");
  if (existing) return existing;
  const created = crypto.randomUUID();
  localStorage.setItem("jobpilot-user", created);
  return created;
}

function textOf(catalog: Catalog, key: string) {
  return catalog[key] || key;
}

export function ChatApp() {
  const [lang, setLang] = useState<Lang>("he");
  const [catalog, setCatalog] = useState<Catalog>({});
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const [pending, setPending] = useState<Pending | null>(null);
  const [draft, setDraft] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [threadId, setThreadId] = useState<string | null>(null);
  const [memory, setMemory] = useState<string[]>([]);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [threads, setThreads] = useState<SavedThread[]>([]);
  const [account, setAccount] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [keyRequired, setKeyRequired] = useState(false);
  const [notice, setNotice] = useState("");
  const [status, setStatus] = useState("");
  const [attachment, setAttachment] = useState<File | null>(null);
  const [queuedNote, setQueuedNote] = useState("");
  const liveAnswer = useRef<number | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const waitingRef = useRef(false);
  const threadRef = useRef<string | null>(null);
  const pendingRef = useRef<Pending | null>(null);
  const queueRef = useRef<{ text: string; file: File | null }[]>([]);

  const t = (key: string) => textOf(catalog, key);

  function push(role: LogEntry["role"], text: string) {
    if (!text) return;
    setEntries((current) => [...current, { id: nextId++, role, text }]);
  }

  function showAnswer(text: string) {
    if (!text) return;
    setEntries((current) => {
      const existing = liveAnswer.current;
      if (existing !== null && current.some((entry) => entry.id === existing)) {
        return current.map((entry) => (entry.id === existing ? { ...entry, text } : entry));
      }
      const id = nextId++;
      liveAnswer.current = id;
      return [...current, { id, role: "assistant", text }];
    });
  }

  function apply(event: StreamEvent) {
    if (event.event === "start" && event.data.thread_id) {
      const id = String(event.data.thread_id);
      threadRef.current = id;
      setThreadId(id);
      localStorage.setItem("jobpilot-thread", id);
    }
    if (event.event === "step") setStatus(String(event.data.label || event.data.node || ""));
    if (event.event === "token") {
      setStatus("");
      showAnswer(String(event.data.text || ""));
    }
    if (event.event === "jobs") {
      const incoming = Array.isArray(event.data.jobs) ? (event.data.jobs as Pending["jobs"]) : [];
      setPending((current) => {
        const previous = current?.type === "select_job" ? current.jobs || [] : [];
        const seen = new Set(previous.map((job) => job.job_id));
        const jobs = [...previous];
        for (const job of incoming || []) {
          if (!job.job_id || seen.has(job.job_id)) continue;
          seen.add(job.job_id);
          jobs.push(job);
        }
        const card: Pending = {
          type: "select_job",
          preview: true,
          jobs,
          question: t("status.pick_job"),
        };
        pendingRef.current = card;
        return card;
      });
    }
    if (event.event === "interrupt") {
      setStatus("");
      liveAnswer.current = null;
      const card = event.data as Pending;
      pendingRef.current = card;
      if (event.data.question) push("assistant", String(event.data.question));
      setPending(card);
    }
    if (event.event === "done") {
      setStatus("");
      pendingRef.current = null;
      setPending(null);
      showAnswer(String(event.data.answer || ""));
    }
    if (event.event === "error") {
      setStatus("");
      push("assistant", String(event.data.message || t("error.internal")));
    }
  }

  function entriesFrom(thread: ThreadState): LogEntry[] {
    const restored: LogEntry[] = (thread.messages || []).map((item) => ({
      id: nextId++,
      role: item.role === "user" ? "user" : "assistant",
      text: item.content || "",
    }));
    const answer = thread.answer || "";
    if (answer && !restored.some((item) => item.role === "assistant" && item.text === answer)) {
      restored.push({ id: nextId++, role: "assistant", text: answer });
    }
    const question = thread.pending?.question || "";
    if (question && !restored.some((item) => item.text === question)) {
      restored.push({ id: nextId++, role: "assistant", text: question });
    }
    return restored;
  }

  async function refreshSide(key: string, id: string) {
    const [items, totals, rows, listed] = await Promise.all([
      getMemory(id, key),
      getUsage(id, key),
      getAudit(id, key),
      getThreads(id, key),
    ]);
    setMemory(items);
    setUsage(totals);
    setAudit(rows);
    setThreads(listed.threads);
    if (listed.profile_id) setAccount(listed.profile_id);
  }

  async function openThread(id: string) {
    if (waitingRef.current || id === threadRef.current) return;
    const thread = await getThread(id, userId(), apiKey);
    if (!thread) {
      setNotice(t("error.internal"));
      return;
    }
    threadRef.current = id;
    setThreadId(id);
    localStorage.setItem("jobpilot-thread", id);
    setEntries(entriesFrom(thread));
    pendingRef.current = thread.pending;
    setPending(thread.pending);
    setNotice("");
    setStatus("");
    queueRef.current = [];
    setQueuedNote("");
    liveAnswer.current = null;
  }

  useEffect(() => {
    const storedLang = localStorage.getItem("jobpilot-lang");
    const initial: Lang = storedLang === "en" ? "en" : "he";
    const storedKey = sessionStorage.getItem("jobpilot-api-key") || "";
    const storedThread = localStorage.getItem("jobpilot-thread");
    setLang(initial);
    setApiKey(storedKey);
    threadRef.current = storedThread;
    setThreadId(storedThread);
    document.documentElement.lang = initial;
    document.documentElement.dir = initial === "he" ? "rtl" : "ltr";
    const id = userId();
    let cancelled = false;
    void (async () => {
      const [messages, required, ready] = await Promise.all([getCatalog(initial), getAccess(), getReadyMessage()]);
      if (cancelled) return;
      setCatalog(messages);
      setKeyRequired(required);
      if (ready) setNotice(ready);
      if (!storedThread || threadRef.current !== storedThread) return;
      const thread = await getThread(storedThread, id, storedKey);
      if (!thread) {
        localStorage.removeItem("jobpilot-thread");
        setThreadId(null);
        return;
      }
      const restored = entriesFrom(thread);
      if (cancelled || threadRef.current !== storedThread) return;
      setEntries(restored);
      pendingRef.current = thread.pending;
      setPending(thread.pending);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (Object.keys(catalog).length === 0) return;
    void refreshSide(apiKey, userId());
  }, [catalog, apiKey]);

  async function run(task: () => Promise<string | null>) {
    waitingRef.current = true;
    setWaiting(true);
    setNotice("");
    setStatus("");
    try {
      const message = await task();
      if (message) setNotice(message);
    } finally {
      waitingRef.current = false;
      setWaiting(false);
      setStatus("");
    }
    void refreshSide(apiKey, userId());
  }

  async function messageWithFile(content: string, file: File | null): Promise<string | null> {
    if (!file) return content;
    const result = await uploadDocument(userId(), apiKey, file);
    if (!result.ok) {
      setNotice(result.message || t("error.document"));
      return null;
    }
    const name = String(result.filename || file.name);
    const note = t("ui.attached").replace("{name}", name);
    return content ? `${content}\n\n${note}` : note;
  }

  async function deliver(text: string, file: File | null, shown = false) {
    const message = await messageWithFile(text, file);
    if (!message) return;
    liveAnswer.current = null;
    if (!shown) push("user", message);
    const current = threadRef.current;
    if (pendingRef.current?.type === "clarify" && current) {
      pendingRef.current = null;
      setPending(null);
      await run(() => postResume(current, userId(), apiKey, lang, { type: "answer", value: message }, apply));
      return;
    }
    // רשימת משרות פתוחה לא בולעת את המשפט הבא. השרת סוגר אותה ומריץ את הבקשה
    if (pendingRef.current) {
      pendingRef.current = null;
      setPending(null);
    }
    await run(() => postChat(userId(), apiKey, lang, current ? { message, thread_id: current } : { message }, apply));
  }

  async function wipeStored() {
    const ok = await wipeProfile(userId(), apiKey);
    if (!ok) {
      setNotice(t("error.internal"));
      return;
    }
    setMemory([]);
    setAudit([]);
    setThreads([]);
    setUsage({ cost_usd: 0, model_calls: 0, run_count: 0 });
    setThreadId(null);
    localStorage.removeItem("jobpilot-thread");
    setEntries([]);
    setPending(null);
    pendingRef.current = null;
    threadRef.current = null;
  }

  async function pump() {
    if (waitingRef.current) return;
    const next = queueRef.current.shift();
    if (!next) {
      setQueuedNote("");
      return;
    }
    await deliver(next.text, next.file, true);
    await pump();
  }

  function hold(text: string, file: File | null) {
    queueRef.current.push({ text, file });
    push("user", text || file?.name || "");
    setQueuedNote(t("ui.queued"));
  }

  async function submitText(text: string, file: File | null) {
    const content = text.trim();
    if (!content && !file) return;
    pinned.current = true;
    if (waitingRef.current) {
      hold(content, file);
      return;
    }
    await deliver(content, file);
    await pump();
  }

  async function sendMessage(event: FormEvent) {
    event.preventDefault();
    const content = draft.trim();
    const file = attachment;
    if (!content && !file) return;
    setDraft("");
    setAttachment(null);
    await submitText(content, file);
  }

  function onComposerKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    event.currentTarget.form?.requestSubmit();
  }

  function onScroll() {
    const node = scroller.current;
    if (!node) return;
    pinned.current = node.scrollHeight - node.scrollTop - node.clientHeight < 80;
  }

  useLayoutEffect(() => {
    const node = scroller.current;
    if (!node || !pinned.current) return;
    const card = node.querySelector("[data-decision-card]");
    if (card) {
      card.scrollIntoView({ block: "nearest" });
      return;
    }
    node.scrollTop = node.scrollHeight;
  }, [entries, pending, status, waiting, notice, queuedNote]);

  async function decide(decision: Decision) {
    pinned.current = true;
    const current = threadRef.current;
    if (!current || waitingRef.current) return;
    pendingRef.current = null;
    setPending(null);
    await run(() => postResume(current, userId(), apiKey, lang, decision, apply));
    await pump();
  }

  const openTitle = entries.find((item) => item.role === "user")?.text.slice(0, 80) || t("ui.chat_untitled");
  const visibleThreads =
    threads.some((item) => item.thread_id === threadId) || !threadId
      ? threads
      : [{ thread_id: threadId, title: openTitle, updated_at: "" }, ...threads];

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-paper text-ink">
      <header className="sticky top-0 z-10 flex items-center justify-between gap-4 bg-accent px-4 py-3 text-paper">
        <div className="min-w-0">
          <h1 className="text-balance text-lg font-semibold leading-6">{t("ui.title")}</h1>
          <p className="truncate text-sm text-paper/80">{t("ui.subtitle")}</p>
          {account ? (
            <p className="truncate text-xs text-paper/70" dir="ltr" title={account}>
              {t("ui.account").replace("{name}", account)}
            </p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center justify-end gap-3">
          {keyRequired ? (
            <input
              className="min-h-11 min-w-0 rounded-md border border-paper/30 bg-transparent px-3 text-paper"
              type="password"
              autoComplete="off"
              placeholder={t("ui.api_key")}
              aria-label={t("ui.api_key")}
              value={apiKey}
              onChange={(event) => {
                const value = event.target.value.trim();
                setApiKey(value);
                sessionStorage.setItem("jobpilot-api-key", value);
              }}
            />
          ) : null}
          <Button
            variant="quiet"
            onClick={() => {
              setThreadId(null);
              localStorage.removeItem("jobpilot-thread");
              setEntries([]);
              setPending(null);
              pendingRef.current = null;
              threadRef.current = null;
              queueRef.current = [];
              setQueuedNote("");
              setNotice("");
            }}
          >
            {t("ui.new_chat")}
          </Button>
          <Button
            variant="quiet"
            onClick={() => {
              const next: Lang = lang === "he" ? "en" : "he";
              setLang(next);
              localStorage.setItem("jobpilot-lang", next);
              document.documentElement.lang = next;
              document.documentElement.dir = next === "he" ? "rtl" : "ltr";
              void getCatalog(next).then(setCatalog);
            }}
          >
            {t("ui.language")}
          </Button>
        </div>
      </header>
      <main className="mx-auto flex min-h-0 w-full max-w-6xl flex-1 gap-4 px-4">
      <aside className="my-4 hidden w-60 shrink-0 overflow-y-auto rounded-2xl border border-ink/10 bg-white p-4 lg:block">
        <ThreadList catalog={catalog} threads={visibleThreads} activeId={threadId} onOpen={(id) => void openThread(id)} />
      </aside>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <details className="border-b border-ink/10 py-2 lg:hidden">
          <summary className="cursor-pointer font-semibold">{t("ui.chats")}</summary>
          <ThreadList catalog={catalog} threads={visibleThreads} activeId={threadId} onOpen={(id) => void openThread(id)} />
        </details>
        <div ref={scroller} className="flex min-h-0 flex-1 flex-col overflow-y-auto" onScroll={onScroll}>
          <MessageLog
            entries={entries}
            empty={t("ui.empty")}
            assistantLabel={t("ui.assistant")}
            suggestions={
              entries.length === 0 && !pending && catalog["ui.suggest_apply"]
                ? [t("ui.suggest_apply"), t("ui.suggest_skills"), t("ui.suggest_links"), t("ui.suggest_people")]
                : []
            }
            onSuggest={(text) => void submitText(text, null)}
          />
          {pending ? (
            <div className="pb-3">
              <DecisionCard pending={pending} catalog={catalog} busy={waiting} onDecide={(decision) => void decide(decision)} />
            </div>
          ) : null}
        </div>
        <div className="flex shrink-0 flex-col bg-paper">
          <form className="flex flex-col gap-2 pb-[max(0.75rem,env(safe-area-inset-bottom))]" onSubmit={(event) => void sendMessage(event)}>
          {notice ? (
            <p className="text-pretty text-sm text-ink" role="alert">
              {notice}
            </p>
          ) : null}
          {waiting ? (
            <p className="flex items-center gap-3 text-sm text-muted">
              <AssistantMark label={t("ui.assistant")} />
              {status || t("ui.thinking")}
            </p>
          ) : null}
          {queuedNote ? <p className="text-pretty text-sm text-muted">{queuedNote}</p> : null}
          <div className="flex items-end gap-2 rounded-2xl border border-ink/10 bg-white p-2 shadow-sm focus-within:border-accent">
            <textarea
              className="max-h-28 min-h-11 min-w-0 flex-1 resize-none bg-transparent px-2 py-2 outline-none"
              rows={1}
              required={!attachment}
              maxLength={4000}
              dir="auto"
              value={draft}
              placeholder={pending?.question || t("ui.placeholder")}
              aria-label={t("ui.placeholder")}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={onComposerKey}
            />
            <Button type="submit" className="shrink-0 rounded-xl" disabled={!draft.trim() && !attachment}>
              {t("ui.send")}
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex min-h-11 w-fit cursor-pointer items-center rounded-full border border-ink/15 bg-white px-4 py-2 text-sm font-semibold">
              {t("ui.attach")}
              <input
                className="sr-only"
                type="file"
                accept=".md,.txt,.pdf,text/plain,text/markdown,application/pdf"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (!file) return;
                  setAttachment(file);
                  setNotice("");
                }}
              />
            </label>
            {attachment ? (
              <span className="min-w-0 truncate text-sm text-muted" dir="auto">
                {attachment.name}
              </span>
            ) : null}
          </div>
          </form>
          <details className="max-h-36 overflow-y-auto lg:hidden">
          <summary className="cursor-pointer font-semibold">{t("ui.details")}</summary>
          <AccountPanel
            catalog={catalog}
            memory={memory}
            usage={usage}
            audit={audit}
            onWipe={() => void wipeStored()}
          />
          </details>
        </div>
      </div>
      <aside className="my-4 hidden w-72 shrink-0 overflow-y-auto rounded-2xl border border-ink/10 bg-white p-4 lg:block">
        <AccountPanel
          catalog={catalog}
          memory={memory}
          usage={usage}
          audit={audit}
          onWipe={() => void wipeStored()}
        />
      </aside>
      </main>
    </div>
  );
}
