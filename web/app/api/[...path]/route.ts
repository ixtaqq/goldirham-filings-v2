import type { NextRequest } from "next/server";
import { API, onBehalfOf } from "@/lib/api";

export const dynamic = "force-dynamic";
export const maxDuration = 120;

// The browser only ever talks to this site, so cookies stay on one address. Streams pass
// straight through.
async function forward(request: NextRequest): Promise<Response> {
  const { pathname, search } = request.nextUrl;
  const sent = new Headers(onBehalfOf(request.headers.get("x-forwarded-for")));
  for (const name of ["accept", "content-type", "cookie", "origin"]) {
    const value = request.headers.get(name);
    if (value) sent.set(name, value);
  }
  try {
    const reply = await fetch(API + pathname + search, {
      method: request.method,
      headers: sent,
      body: request.method === "POST" ? await request.text() : undefined,
      redirect: "manual",
      cache: "no-store",
      signal: request.signal,
    });
    const back = new Headers({ "cache-control": "no-store, no-transform" });
    for (const name of ["content-type", "location", "retry-after"]) {
      const value = reply.headers.get(name);
      if (value) back.set(name, value);
    }
    for (const cookie of reply.headers.getSetCookie()) back.append("set-cookie", cookie);
    return new Response(reply.body, { status: reply.status, headers: back });
  } catch {
    const error = "The filings service isn't responding. Try again in a minute.";
    return Response.json({ error }, { status: 503 });
  }
}

export { forward as GET, forward as POST };
