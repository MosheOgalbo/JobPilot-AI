import { useRef } from "react";

import { Button } from "@/components/ui/button";
import type { AuditRow, Catalog, Usage } from "@/lib/types";

function textOf(catalog: Catalog, key: string) {
  return catalog[key] || key;
}

export function AccountPanel({
  catalog,
  memory,
  usage,
  audit,
  onWipe,
}: {
  catalog: Catalog;
  memory: string[];
  usage: Usage | null;
  audit: AuditRow[];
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
          <ul className="flex flex-col gap-1 text-pretty text-muted">
            {memory.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {usageText ? <p className="tabular-nums text-muted">{usageText}</p> : null}
      {audit.length > 0 ? (
        <div className="flex min-w-0 flex-col gap-2">
          <h2 className="font-semibold">{t("ui.audit")}</h2>
          <ul className="flex flex-col gap-1">
            {audit.map((row) => (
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
