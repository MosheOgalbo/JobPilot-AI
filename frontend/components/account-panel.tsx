import { useRef } from "react";

import { Button } from "@/components/ui/button";
import type { ApplicationRow, AuditRow, Catalog, MemoryConflict, Usage } from "@/lib/types";

const STATUSES = ["shortlisted", "draft_created", "applied_manually", "interview", "rejected", "offer"] as const;

function textOf(catalog: Catalog, key: string) {
  return catalog[key] || key;
}

function remembered(line: string, t: (key: string) => string): string {
  const match = /^(?:preference|fact|outcome)\s+([^=]+)=(.*)$/.exec(line.trim());
  if (!match) return line;
  const key = match[1].trim();
  const value = match[2].trim();
  const named = (catalogKey: string, fallback: string) => {
    const label = t(catalogKey);
    return label === catalogKey ? fallback : label;
  };
  if (key === "language") {
    const label = value === "he" ? named("ui.lang_he", value) : value === "en" ? named("ui.lang_en", value) : value;
    return t("ui.memory_language").replace("{value}", label);
  }
  if (key === "last_intent") return t("ui.memory_intent").replace("{value}", named(`ui.intent_${value}`, value));
  if (key === "selected_job") return t("ui.memory_job").replace("{value}", value);
  if (key === "last_write") return t("ui.memory_write").replace("{value}", named(`ui.write_${value}`, value));
  return value;
}

function memoryKey(line: string): string {
  const match = /^(?:preference|fact|outcome)\s+([^=]+)=/.exec(line.trim());
  return match ? match[1].trim() : "";
}

function memoryValue(line: string): string {
  const match = /^(?:preference|fact|outcome)\s+[^=]+=(.*)$/.exec(line.trim());
  return match ? match[1].trim() : line;
}

export function AccountPanel({
  catalog,
  memory,
  conflicts,
  usage,
  audit,
  applications,
  onStatus,
  onEditMemory,
  onDeleteMemory,
  onSettle,
  onWipe,
}: {
  catalog: Catalog;
  memory: string[];
  conflicts: MemoryConflict[];
  usage: Usage | null;
  audit: AuditRow[];
  applications: ApplicationRow[];
  onStatus: (jobId: string, status: string) => void;
  onEditMemory: (memoryKey: string, content: string) => void;
  onDeleteMemory: (memoryKey: string) => void;
  onSettle: (memoryKey: string, accept: boolean) => void;
  onWipe: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const t = (key: string) => textOf(catalog, key);
  const usageText = usage
    ? t("ui.usage")
        .replace("{cost}", usage.cost_usd.toFixed(4))
        .replace("{runs}", String(usage.run_count))
        .replace("{calls}", String(usage.model_calls))
    : "";

  return (
    <section className="flex flex-col gap-4 text-sm">
      {memory.length > 0 ? (
        <div className="flex min-w-0 flex-col gap-2">
          <h2 className="font-semibold">{t("ui.memory")}</h2>
          <ul className="flex flex-col gap-2 text-pretty text-muted">
            {memory.map((item) => {
              const key = memoryKey(item);
              return (
                <li key={item} className="flex min-w-0 flex-col gap-1">
                  <span>{remembered(item, t)}</span>
                  {key ? (
                    <span className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        className="text-sm font-semibold text-ink"
                        onClick={() => {
                          const next = window.prompt(t("ui.memory_edit"), memoryValue(item));
                          if (next && next.trim()) onEditMemory(key, next.trim());
                        }}
                      >
                        {t("ui.memory_edit")}
                      </button>
                      <button type="button" className="text-sm font-semibold text-ink" onClick={() => onDeleteMemory(key)}>
                        {t("ui.memory_delete")}
                      </button>
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
      {conflicts.length > 0 ? (
        <ul className="flex flex-col gap-2">
          {conflicts.map((item) => (
            <li key={item.memory_key} className="flex flex-col gap-1">
              <p className="text-pretty">{t("ui.memory_conflict").replace("{key}", item.memory_key)}</p>
              <span className="flex flex-wrap gap-2">
                <button type="button" className="text-sm font-semibold" onClick={() => onSettle(item.memory_key, true)}>
                  {t("ui.memory_accept")}
                </button>
                <button type="button" className="text-sm font-semibold" onClick={() => onSettle(item.memory_key, false)}>
                  {t("ui.memory_reject")}
                </button>
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {applications.length > 0 ? (
        <div className="flex min-w-0 flex-col gap-2">
          <h2 className="font-semibold">{t("ui.applications")}</h2>
          <ul className="flex flex-col gap-2">
            {applications.map((row) => (
              <li key={row.job_id} className="flex min-w-0 flex-col gap-1">
                <span className="truncate text-ink">
                  {row.company} · {row.title}
                </span>
                <select
                  className="min-h-11 rounded-md border border-ink/15 bg-white px-2"
                  value={row.status}
                  aria-label={t("ui.applications")}
                  onChange={(event) => onStatus(row.job_id, event.target.value)}
                >
                  {STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {t(`ui.status_${status}`)}
                    </option>
                  ))}
                </select>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {usageText ? <p className="tabular-nums text-muted">{usageText}</p> : null}
      {audit.length > 0 ? (
        <div className="flex min-w-0 flex-col gap-2">
          <h2 className="font-semibold">{t("ui.audit")}</h2>
          <ul className="flex flex-col gap-1">
            {audit.slice(0, 5).map((row) => (
              <li key={`${row.tool_name}-${row.ts || row.outcome}`} dir="ltr" className="min-w-0 text-start text-muted">
                <span className="font-semibold text-ink">{row.tool_name}</span> {row.outcome}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div>
        <Button variant="secondary" onClick={() => dialog.current?.showModal()}>
          {t("ui.wipe")}
        </Button>
        <dialog ref={dialog} className="w-[min(28rem,calc(100%-2rem))] rounded-md bg-paper p-4 text-ink backdrop:bg-ink/40">
          <form method="dialog" className="flex flex-col gap-4">
            <h2 className="text-balance text-lg font-semibold">{t("ui.wipe_title")}</h2>
            <p className="text-pretty text-muted">{t("ui.wipe_body")}</p>
            <div className="flex flex-wrap gap-3">
              <Button
                variant="primary"
                onClick={() => {
                  dialog.current?.close();
                  onWipe();
                }}
              >
                {t("ui.wipe")}
              </Button>
              <Button variant="secondary" onClick={() => dialog.current?.close()}>
                {t("ui.keep")}
              </Button>
            </div>
          </form>
        </dialog>
      </div>
    </section>
  );
}
