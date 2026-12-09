import { readEvents } from "./sse";
import type { AuditRow, Catalog, Decision, Lang, StreamEvent, ThreadState, Usage } from "./types";

function headers(userId: string, apiKey: string, lang: Lang): Headers {
  const value = new Headers({ "accept-language": lang, "x-jobpilot-user": userId });
  if (apiKey) value.set("x-jobpilot-key", apiKey);
  return value;
}

async function problem(response: Response): Promise<string> {
  const body = (await response.json()) as { message?: string };
  return body.message || "";
}

export async function getCatalog(lang: Lang): Promise<Catalog> {
  const response = await fetch(`/api/messages/${lang}`);
  if (!response.ok) return {};
  return (await response.json()) as Catalog;
}

export async function getAccess(): Promise<boolean> {
  const response = await fetch("/api/access");
  if (!response.ok) return false;
  const body = (await response.json()) as { required?: boolean };
  return Boolean(body.required);
}

export async function getReadyMessage(): Promise<string | null> {
  const response = await fetch("/ready");
  if (response.ok) return null;
  try {
    const body = (await response.json()) as { message?: string };
    return body.message || "";
  } catch {
    return "";
  }
}

export async function getThread(threadId: string, userId: string, apiKey: string): Promise<ThreadState | null> {
  const response = await fetch(`/api/threads/${threadId}`, { headers: headers(userId, apiKey, "he") });
  if (!response.ok) return null;
  return (await response.json()) as ThreadState;
}

export async function getMemory(userId: string, apiKey: string): Promise<string[]> {
  const response = await fetch("/api/memory", { headers: headers(userId, apiKey, "he") });
  if (!response.ok) return [];
  const body = (await response.json()) as { items?: string[] };
  return body.items || [];
}

export async function getUsage(userId: string, apiKey: string): Promise<Usage> {
  const response = await fetch("/api/usage", { headers: headers(userId, apiKey, "he") });
  if (!response.ok) return { cost_usd: 0, model_calls: 0, run_count: 0 };
  const body = (await response.json()) as Partial<Usage>;
  return {
    cost_usd: Number(body.cost_usd || 0),
    model_calls: Number(body.model_calls || 0),
    run_count: Number(body.run_count || 0),
  };
}

export async function getAudit(userId: string, apiKey: string): Promise<AuditRow[]> {
  const response = await fetch("/api/audit", { headers: headers(userId, apiKey, "he") });
  if (!response.ok) return [];
  const body = (await response.json()) as { rows?: AuditRow[] };
  return body.rows || [];
}

export async function uploadDocument(userId: string, apiKey: string, file: File): Promise<{ filename?: string; message?: string; ok: boolean }> {
  const response = await fetch("/api/profile/documents", {
    method: "POST",
    headers: headers(userId, apiKey, "he"),
    body: (() => {
      const form = new FormData();
      form.append("file", file);
      return form;
    })(),
  });
  const body = (await response.json()) as { filename?: string; message?: string };
  return { ...body, ok: response.ok };
}

export async function wipeProfile(userId: string, apiKey: string): Promise<boolean> {
  const response = await fetch("/api/profile/data", { method: "DELETE", headers: headers(userId, apiKey, "he") });
  return response.ok;
}

export async function postChat(
  userId: string,
  apiKey: string,
  lang: Lang,
  body: { message: string; thread_id?: string },
  onEvent: (event: StreamEvent) => void,
): Promise<string | null> {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { ...Object.fromEntries(headers(userId, apiKey, lang)), "content-type": "application/json", accept: "text/event-stream" },
    body: JSON.stringify({ ...body, lang, user_id: userId }),
  });
  if (!response.ok) return problem(response);
  await readEvents(response, onEvent);
  return null;
}

export async function postResume(
  threadId: string,
  userId: string,
  apiKey: string,
  lang: Lang,
  decision: Decision,
  onEvent: (event: StreamEvent) => void,
): Promise<string | null> {
  const response = await fetch(`/api/threads/${threadId}/resume`, {
    method: "POST",
    headers: { ...Object.fromEntries(headers(userId, apiKey, lang)), "content-type": "application/json", accept: "text/event-stream" },
    body: JSON.stringify({ decision, user_id: userId }),
  });
  if (!response.ok) return problem(response);
  await readEvents(response, onEvent);
  return null;
}
