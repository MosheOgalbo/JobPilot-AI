import { NextRequest } from "next/server";

const HOP_BY_HOP = new Set(["host", "connection", "content-length", "transfer-encoding"]);

export async function proxyTo(request: NextRequest, pathname: string): Promise<Response> {
  const base = (process.env.API_INTERNAL_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
  const headers = new Headers();
  request.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) headers.set(key, value);
  });
  const init: RequestInit = { method: request.method, headers, cache: "no-store" };
  if (request.method !== "GET" && request.method !== "HEAD") {
    init.body = await request.arrayBuffer();
  }
  const upstream = await fetch(`${base}${pathname}${request.nextUrl.search}`, init);
  const responseHeaders = new Headers();
  const type = upstream.headers.get("content-type");
  if (type) responseHeaders.set("content-type", type);
  responseHeaders.set("cache-control", "no-cache, no-transform");
  responseHeaders.set("x-accel-buffering", "no");
  const source = upstream.body;
  if (!source) return new Response(null, { status: upstream.status, headers: responseHeaders });
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const reader = source.getReader();
      try {
        while (true) {
          const chunk = await reader.read();
          if (chunk.done) break;
          controller.enqueue(chunk.value);
        }
      } finally {
        controller.close();
      }
    },
  });
  return new Response(stream, { status: upstream.status, headers: responseHeaders });
}
