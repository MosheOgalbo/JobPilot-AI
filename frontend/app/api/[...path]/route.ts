import { NextRequest } from "next/server";

import { proxyTo } from "@/lib/upstream";

async function forward(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxyTo(request, `/api/${path.join("/")}`);
}

export const dynamic = "force-dynamic";
export const GET = forward;
export const POST = forward;
export const PATCH = forward;
export const DELETE = forward;
