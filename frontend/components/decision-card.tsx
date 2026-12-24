import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { Catalog, Decision, Pending } from "@/lib/types";

function textOf(catalog: Catalog, key: string) {
  return catalog[key] || key;
}

export function DecisionCard({
  pending,
  catalog,
  busy,
  onDecide,
}: {
  pending: Pending;
  catalog: Catalog;
  busy: boolean;
  onDecide: (decision: Decision) => void;
}) {
  const [jobId, setJobId] = useState(pending.jobs?.[0]?.job_id || "");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const t = (key: string) => textOf(catalog, key);
  const decisions = (pending.allowed_decisions || []).filter((kind) => kind !== "answer");
  const primary = decisions.find((kind) => kind === "approve" || kind === "select") || decisions[0];
  const preview = Boolean(pending.preview);
  const pickable = pending.type === "select_job" && !preview;

  function label(kind: string) {
    if (kind === "approve" || kind === "select") return t("approval.approve");
    if (kind === "reject" || kind === "cancel") return t("approval.reject");
    if (kind === "edit") return t("ui.edit");
    return kind;
  }

  function decide(kind: Decision["type"]) {
    if (kind === "select") {
      onDecide({ type: "select", job_id: jobId || pending.jobs?.[0]?.job_id });
      return;
    }
    if (kind === "edit") {
      if (!subject.trim()) return;
      onDecide({ type: "edit", args: { subject: subject.trim(), body: body.trim() || subject.trim() } });
      return;
    }
    onDecide({ type: kind });
  }

  return (
    <section data-decision-card className="flex flex-col gap-3 rounded-2xl border border-ink/10 bg-white p-4 shadow-sm">
      <h2 className="shrink-0 text-balance text-base font-semibold leading-6">
        {pending.question || (pending.type === "select_job" ? t("status.pick_job") : t("approval.title"))}
      </h2>
      {(pending.issues || []).map((issue) => (
        <p key={issue} className="text-pretty text-sm text-muted">
          {issue}
        </p>
      ))}
      {(pending.actions || []).map((action) => {
        const recipient = typeof action.args?.to === "string" ? action.args.to : "";
        return (
          <div key={action.tool || action.preview} className="flex min-w-0 flex-col gap-2">
            <p className="text-pretty">{action.preview || action.tool}</p>
            {action.tool === "gmail_create_draft" ? (
              <p className="text-pretty text-sm">
                {recipient ? t("ui.draft_to").replace("{email}", recipient) : t("ui.draft_to_missing")}
              </p>
            ) : null}
            <code dir="ltr" className="overflow-x-auto text-start text-xs text-muted">
              {JSON.stringify(action.args || {})}
            </code>
          </div>
        );
      })}
      {(pending.jobs || []).length > 0 ? (
        <div className="flex max-h-[max(12rem,min(24rem,calc(100dvh-26rem)))] flex-col gap-2 overflow-y-auto">
          {(pending.jobs || []).map((job) => {
            const id = job.job_id || "";
            const selected = id === jobId;
            const score = Number.isFinite(job.score) ? t("ui.fit_score").replace("{score}", String(job.score)) : "";
            const known = job.origin === "rag" || job.origin === "tavily" || job.origin === "web" || job.origin === "board";
            const origin = known ? t(`ui.origin_${job.origin}`) : "";
            const url = job.url?.startsWith("http") ? job.url : "";
            return (
              <div
                key={id || job.title}
                className={`min-w-0 rounded-xl border px-3 py-3 ${selected ? "border-accent bg-accent/5" : "border-ink/10 bg-paper"} ${pickable ? "hover:border-accent" : ""}`}
              >
                <button
                  type="button"
                  aria-pressed={selected}
                  disabled={busy || !id}
                  className="w-full text-start disabled:opacity-50"
                  onClick={() => {
                    setJobId(id);
                    if (pickable) onDecide({ type: "select", job_id: id });
                  }}
                >
                  <span className="block text-pretty font-semibold leading-6">{job.title}</span>
                  <span className="mt-0.5 block text-sm text-muted">{job.company}</span>
                  {origin ? <span className="mt-1 block text-sm font-medium">{origin}</span> : null}
                  <span className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted">
                    {score ? <span className="tabular-nums">{score}</span> : null}
                    {id ? (
                      <span dir="ltr" className="text-start">
                        {t("ui.job_ref").replace("{id}", id)}
                      </span>
                    ) : null}
                  </span>
                </button>
                {url ? (
                  <a href={url} dir="ltr" target="_blank" rel="noreferrer" className="mt-2 block break-all text-start text-xs text-accent underline">
                    {url}
                  </a>
                ) : null}
              </div>
            );
          })}
        </div>
      ) : null}
      {decisions.includes("edit") ? (
        <div className="flex flex-col gap-2">
          <input
            className="min-h-11 rounded-md border border-ink/15 px-3"
            value={subject}
            placeholder={t("ui.edit")}
            aria-label={t("ui.edit")}
            onChange={(event) => setSubject(event.target.value)}
          />
          <textarea
            className="min-h-24 rounded-md border border-ink/15 px-3 py-2"
            dir="auto"
            value={body}
            aria-label={t("ui.placeholder")}
            onChange={(event) => setBody(event.target.value)}
          />
        </div>
      ) : null}
      {preview ? (
        <p className="text-pretty text-sm text-muted">{t("ui.results_arriving")}</p>
      ) : (
        <div className="flex shrink-0 flex-wrap gap-2 border-t border-ink/10 pt-3">
          {decisions.map((kind) => (
            <Button key={kind} variant={kind === primary ? "primary" : "secondary"} disabled={busy} onClick={() => decide(kind)}>
              {label(kind)}
            </Button>
          ))}
        </div>
      )}
    </section>
  );
}
