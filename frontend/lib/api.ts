import { liveStream } from "./live";
import type { ApplicationRow, AuditRow, Catalog, Decision, Inbox, Lang, MemoryConflict, MemoryFactRow, StreamEvent, ThreadList, ThreadState, Usage } from "./types";

function headers(userId: string, apiKey: string, lang: Lang): Headers {
  const value = new Headers({ "accept-language": lang, "x-jobpilot-user": userId });
  if (apiKey) value.set("x-jobpilot-key", apiKey);
  return value;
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

export async function getThreads(userId: string, apiKey: string): Promise<ThreadList> {
  const response = await fetch("/api/threads", { headers: headers(userId, apiKey, "he") });
  if (!response.ok) return { profile_id: "", threads: [] };
  const body = (await response.json()) as Partial<ThreadList>;
  return { profile_id: String(body.profile_id || ""), threads: body.threads || [] };
}

export async function getThread(threadId: string, userId: string, apiKey: string): Promise<ThreadState | null> {
  const response = await fetch(`/api/threads/${threadId}`, { headers: headers(userId, apiKey, "he") });
  if (!response.ok) return null;
  return (await response.json()) as ThreadState;
}

export async function getMemory(userId: string, apiKey: string): Promise<{ items: string[]; facts: MemoryFactRow[]; conflicts: MemoryConflict[] }> {
  const response = await fetch("/api/memory", { headers: headers(userId, apiKey, "he") });
  if (!response.ok) return { items: [], facts: [], conflicts: [] };
  const body = (await response.json()) as { items?: string[]; facts?: MemoryFactRow[]; conflicts?: MemoryConflict[] };
  return { items: body.items || [], facts: body.facts || [], conflicts: body.conflicts || [] };
}

export async function getInbox(userId: string, apiKey: string): Promise<Inbox> {
  const response = await fetch("/api/inbox", { headers: headers(userId, apiKey, "he") });
  if (!response.ok) return { waiting: [], stale_applications: [], proposals: [] };
  const body = (await response.json()) as Partial<Inbox>;
  return {
    waiting: body.waiting || [],
    stale_applications: body.stale_applications || [],
    proposals: body.proposals || [],
  };
}

export async function patchMemory(userId: string, apiKey: string, memoryKey: string, content: string): Promise<boolean> {
  const response = await fetch(`/api/memory/${encodeURIComponent(memoryKey)}`, {
    method: "PATCH",
    headers: (() => {
      const value = headers(userId, apiKey, "he");
      value.set("content-type", "application/json");
      return value;
    })(),
    body: JSON.stringify({ content }),
  });
  return response.ok;
}

export async function deleteMemory(userId: string, apiKey: string, memoryKey: string): Promise<boolean> {
  const response = await fetch(`/api/memory/${encodeURIComponent(memoryKey)}`, {
    method: "DELETE",
    headers: headers(userId, apiKey, "he"),
  });
  return response.ok;
}

export async function settleMemory(userId: string, apiKey: string, memoryKey: string, accept: boolean): Promise<boolean> {
  const response = await fetch(`/api/memory/${encodeURIComponent(memoryKey)}/conflict`, {
    method: "POST",
    headers: (() => {
      const value = headers(userId, apiKey, "he");
      value.set("content-type", "application/json");
      return value;
    })(),
    body: JSON.stringify({ accept }),
  });
  return response.ok;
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

export async function getApplications(userId: string, apiKey: string): Promise<ApplicationRow[]> {
  const response = await fetch("/api/applications", { headers: headers(userId, apiKey, "he") });
  if (!response.ok) return [];
  const body = (await response.json()) as { applications?: ApplicationRow[] };
  return body.applications || [];
}

export async function patchApplication(userId: string, apiKey: string, jobId: string, status: string): Promise<boolean> {
  const response = await fetch(`/api/applications/${encodeURIComponent(jobId)}`, {
    method: "PATCH",
    headers: (() => {
      const value = headers(userId, apiKey, "he");
      value.set("content-type", "application/json");
      return value;
    })(),
    body: JSON.stringify({ status }),
  });
  return response.ok;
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
  return liveStream("chat", { ...body, lang, user_id: userId, api_key: apiKey }, onEvent);
}

export async function postResume(
  threadId: string,
  userId: string,
  apiKey: string,
  lang: Lang,
  decision: Decision,
  onEvent: (event: StreamEvent) => void,
): Promise<string | null> {
  return liveStream("resume", { thread_id: threadId, decision, user_id: userId, api_key: apiKey, lang }, onEvent);
}
