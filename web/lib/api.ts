import "server-only";
import { headers } from "next/headers";

export const API = process.env.API_ORIGIN ?? "http://localhost:8000";

/** Headers that tell the API which visitor a request is for, so limits apply per person. */
export function onBehalfOf(address: string | null): Record<string, string> {
  return {
    "x-filings-proxy": process.env.PROXY_TOKEN ?? "",
    "x-filings-visitor": address?.split(",")[0]?.trim() || "unknown",
  };
}

/** `down` means the service failed, so the same request may work later. */
export type Reply<T> =
  | { data: T; error: null; down: false }
  | { data: null; error: string; down: boolean };

/** Read from the API while rendering a page. A reply is kept for `cache` seconds, for everyone or
 *  for this visitor only. Costly requests are kept per visitor, so each has their own limit. */
export async function read<T>(path: string, cache = 0, shared = cache > 0): Promise<Reply<T>> {
  try {
    const visitor = shared ? "website" : (await headers()).get("x-forwarded-for");
    const response = await fetch(API + path, {
      headers: onBehalfOf(visitor),
      signal: AbortSignal.timeout(25_000),
      ...(cache ? { next: { revalidate: cache } } : { cache: "no-store" as const }),
    });
    const body = await response.json();
    if (response.ok) return { data: body as T, error: null, down: false };
    return {
      data: null,
      error: body.error ?? "That didn't work. Try again soon.",
      down: response.status >= 500,
    };
  } catch {
    return {
      data: null,
      error: "The filings service isn't responding. Try again in a minute.",
      down: true,
    };
  }
}
