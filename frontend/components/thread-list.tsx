import type { Catalog, Inbox, SavedThread } from "@/lib/types";

function textOf(catalog: Catalog, key: string) {
  return catalog[key] || key;
}

export function ThreadList({
  catalog,
  threads,
  inbox,
  activeId,
  onOpen,
}: {
  catalog: Catalog;
  threads: SavedThread[];
  inbox: Inbox;
  activeId: string | null;
  onOpen: (threadId: string) => void;
}) {
  const t = (key: string) => textOf(catalog, key);
  const waiting = inbox.waiting;
  const proposals = inbox.proposals || [];
  return (
    <nav aria-label={t("ui.chats")} className="flex min-h-0 flex-col gap-2">
      <h2 className="font-semibold">{t("ui.waiting")}</h2>
      {waiting.length === 0 && inbox.stale_applications.length === 0 && proposals.length === 0 ? (
        <p className="text-pretty text-sm text-muted">{t("ui.waiting_empty")}</p>
      ) : null}
      <ul className="flex flex-col gap-1">
        {waiting.map((item) => (
          <li key={`wait-${item.thread_id}`}>
            <button
              type="button"
              className="w-full truncate rounded-xl bg-white px-3 py-2.5 text-start text-sm text-ink hover:bg-white"
              onClick={() => onOpen(item.thread_id)}
            >
              <span className="font-semibold">{t("ui.pending_badge")}</span>
              {" · "}
              {item.title || t("ui.chat_untitled")}
            </button>
          </li>
        ))}
        {inbox.stale_applications.map((row) => (
          <li key={`stale-${row.job_id}`} className="truncate px-3 py-1 text-sm text-muted">
            {t("ui.stale_application").replace("{company}", row.company).replace("{title}", row.title)}
          </li>
        ))}
        {proposals.map((row) => (
          <li key={`proposal-${row.proposal_key}`} className="truncate px-3 py-1 text-sm text-muted">
            {row.summary || t("ui.job_proposal").replace("{company}", row.company).replace("{title}", row.title)}
          </li>
        ))}
      </ul>
      <h2 className="font-semibold">{t("ui.chats")}</h2>
      {threads.length === 0 ? <p className="text-pretty text-sm text-muted">{t("ui.no_chats")}</p> : null}
      <ul className="flex min-h-0 flex-col gap-1 overflow-y-auto">
        {threads.map((thread) => {
          const current = thread.thread_id === activeId;
          const title = thread.title || t("ui.chat_untitled");
          return (
            <li key={thread.thread_id}>
              <button
                type="button"
                aria-current={current ? "page" : undefined}
                title={title}
                className={`w-full truncate rounded-xl px-3 py-2.5 text-start text-sm ${current ? "bg-accent text-paper" : "bg-white/70 text-ink hover:bg-white"}`}
                onClick={() => onOpen(thread.thread_id)}
              >
                {thread.pending ? `${t("ui.pending_badge")} · ${title}` : title}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
