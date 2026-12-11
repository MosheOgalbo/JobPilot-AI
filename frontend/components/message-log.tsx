type Role = "user" | "assistant" | "step";

function linkify(text: string) {
  const parts = text.split(/(https?:\/\/[^\s<>"']+)/g);
  return parts.map((part, index) => {
    if (!part.startsWith("http")) return <span key={index}>{part}</span>;
    const url = part.replace(/[.,);]+$/, "");
    const tail = part.slice(url.length);
    return (
      <span key={index}>
        <a href={url} dir="ltr" target="_blank" rel="noreferrer" className="break-all text-accent underline">
          {url}
        </a>
        {tail}
      </span>
    );
  });
}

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

export function MessageLog({
  entries,
  empty,
  assistantLabel,
  suggestions = [],
  onSuggest,
}: {
  entries: LogEntry[];
  empty: string;
  assistantLabel: string;
  suggestions?: string[];
  onSuggest?: (text: string) => void;
}) {
  return (
    <ol className="flex flex-col gap-3 py-4" aria-live="polite">
      {entries.length === 0 ? (
        <li className="flex flex-col gap-4">
          <div className="flex items-start gap-3">
            <AssistantMark label={assistantLabel} />
            <p className="pt-1 text-pretty text-muted">{empty}</p>
          </div>
        </li>
      ) : null}
      {entries.map((entry) => {
        if (entry.role === "step") {
          return (
            <li key={entry.id} className="ps-11 text-sm text-muted">
              <span className="me-2 inline-block size-1.5 rounded-full bg-accent/70 align-middle" aria-hidden="true" />
              {entry.text}
            </li>
          );
        }
        if (entry.role === "user") {
          return (
            <li key={entry.id} dir="auto" className="max-w-[85%] self-end rounded-2xl bg-accent px-4 py-2.5 text-pretty leading-6 text-paper shadow-sm">
              {entry.text}
            </li>
          );
        }
        return (
          <li key={entry.id} className="flex items-start gap-3">
            <AssistantMark label={assistantLabel} />
            <div dir="auto" className="min-w-0 max-w-[85%] whitespace-pre-wrap rounded-2xl border border-ink/10 bg-white px-4 py-3 text-pretty leading-6 shadow-sm">
              {linkify(entry.text)}
            </div>
          </li>
        );
      })}
      {suggestions.length > 0 ? (
        <li className="flex flex-wrap gap-2 ps-11">
          {suggestions.map((label) => (
            <button
              key={label}
              type="button"
              className="rounded-full border border-ink/15 bg-white px-3 py-2 text-start text-sm text-ink hover:border-accent"
              onClick={() => onSuggest?.(label)}
            >
              {label}
            </button>
          ))}
        </li>
      ) : null}
    </ol>
  );
}
