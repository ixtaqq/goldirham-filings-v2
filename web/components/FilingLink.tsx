"use client";

import Link, { useLinkStatus } from "next/link";
import { evidenceLink } from "@/lib/format";

type Place = Parameters<typeof evidenceLink>[0];

/** A link to words in a filing. It says so when the page takes a moment to come. */
export function FilingLink({ place, children }: { place: Place; children: React.ReactNode }) {
  return (
    <Link href={evidenceLink(place)} prefetch={false}>
      {children}
      <Opening />
    </Link>
  );
}

function Opening() {
  const { pending } = useLinkStatus();
  return (
    <span className="opening" data-on={pending || undefined} aria-hidden="true">
      …
    </span>
  );
}
