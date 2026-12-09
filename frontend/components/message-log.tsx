type Role = "user" | "assistant" | "step";

export type LogEntry = { id: number; role: Role; text: string };

export function AssistantMark({ label }: { label: string }) {
  return (
    <span
      className="grid size-8 shrink-0 place-items-center rounded-full bg-accent text-paper"
      role="img"
      aria-label={label}
    >
      <svg viewBox="0 0 24 24" className="size-4" fill="currentColor" aria-hidden="true">
        <path d="M12 2.2 13.7 8.6 20.2 10.2 13.7 11.8 12 18.2 10.3 11.8 3.8 10.2 10.3 8.6 12 2.2Z" />
        <path d="M18.2 14.4 19 16.6 21.2 17.4 19 18.2 18.2 20.4 17.4 18.2 15.2 17.4 17.4 16.6 18.2 14.4Z" />
      </svg>
    </span>
  );
}

export function MessageLog({ entries, empty, assistantLabel }: { entries: LogEntry[]; empty: string; assistantLabel: string }) {
  return (
    <ol className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto py-4" aria-live="polite">
      {entries.length === 0 ? (
        <li className="flex items-start gap-3">
          <AssistantMark label={assistantLabel} />
          <p className="pt-1 text-pretty text-muted">{empty}</p>
        </li>
      ) : null}
      {entries.map((entry) => {
        if (entry.role === "step") {
          return (
            <li key={entry.id} className="ps-11 text-sm text-muted">
              {entry.text}
            </li>
          );
        }
        if (entry.role === "user") {
          return (
            <li key={entry.id} dir="auto" className="max-w-[40rem] self-end rounded-md bg-accent px-4 py-3 text-pretty text-paper">
              {entry.text}
            </li>
          );
        }
        return (
          <li key={entry.id} className="flex items-start gap-3">
            <AssistantMark label={assistantLabel} />
            <div dir="auto" className="min-w-0 max-w-[40rem] rounded-md bg-white px-4 py-3 text-pretty shadow-sm">
              {entry.text}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
