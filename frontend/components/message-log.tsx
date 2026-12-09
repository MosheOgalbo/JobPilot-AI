type Role = "user" | "assistant" | "step";

export type LogEntry = { id: number; role: Role; text: string };

export function MessageLog({ entries, empty }: { entries: LogEntry[]; empty: string }) {
  return (
    <ol className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto" aria-live="polite">
      {entries.length === 0 ? <li className="text-pretty text-muted">{empty}</li> : null}
      {entries.map((entry) => (
        <li
          key={entry.id}
          dir={entry.role === "step" ? undefined : "auto"}
          className={
            entry.role === "step"
              ? "text-sm text-muted"
              : entry.role === "user"
                ? "max-w-[40rem] self-end rounded-md bg-accent px-4 py-3 text-pretty text-paper"
                : "max-w-[40rem] rounded-md bg-white px-4 py-3 text-pretty shadow-sm"
          }
        >
          {entry.text}
        </li>
      ))}
    </ol>
  );
}
