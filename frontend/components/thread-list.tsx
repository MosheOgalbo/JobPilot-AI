import type { Catalog, SavedThread } from "@/lib/types";

function textOf(catalog: Catalog, key: string) {
  return catalog[key] || key;
}

export function ThreadList({
  catalog,
  threads,
  activeId,
  onOpen,
}: {
  catalog: Catalog;
  threads: SavedThread[];
  activeId: string | null;
  onOpen: (threadId: string) => void;
}) {
  const t = (key: string) => textOf(catalog, key);
  return (
    <nav aria-label={t("ui.chats")} className="flex min-h-0 flex-col gap-2">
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
                {title}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
