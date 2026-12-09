import { NextRequest } from "next/server";

import { proxyTo } from "@/lib/upstream";

export const dynamic = "force-dynamic";

export function GET(request: NextRequest) {
  return proxyTo(request, "/health");
}
