import { NextRequest } from "next/server";

const CHAT_CAP = 64 * 1024;
const DOCUMENT_CAP = 8 * 1024 * 1024;

const HOP_BY_HOP = new Set([
  "host",
  "connection",
  "content-length",
  "transfer-encoding",
  "accept-encoding",
]);

export async function proxyTo(request: NextRequest, pathname: string): Promise<Response> {
  const base = (process.env.API_INTERNAL_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
  const headers = new Headers();
  request.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) headers.set(key, value);
  });
  const init: RequestInit = { method: request.method, headers, cache: "no-store" };
  if (request.method !== "GET" && request.method !== "HEAD") {
    const body = await request.arrayBuffer();
    const cap = pathname === "/api/profile/documents" ? DOCUMENT_CAP : CHAT_CAP;
    if (body.byteLength > cap) {
      const english = (request.headers.get("accept-language") || "").toLowerCase().startsWith("en");
      return new Response(
        JSON.stringify({
          code: "request_too_large",
          message: english ? "The request is too large." : "הבקשה גדולה מדי.",
        }),
        { status: 413, headers: { "content-type": "application/json" } },
      );
    }
    init.body = body;
  }
  const upstream = await fetch(`${base}${pathname}${request.nextUrl.search}`, init);
  const responseHeaders = new Headers();
  const type = upstream.headers.get("content-type");
  if (type) responseHeaders.set("content-type", type);
  responseHeaders.set("cache-control", "no-cache, no-transform");
  responseHeaders.set("x-accel-buffering", "no");
  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}
