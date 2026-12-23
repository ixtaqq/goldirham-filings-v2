"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const PAGES = [
  ["/", "Ask"],
  ["/compare", "Compare"],
  ["/coverage", "Coverage"],
  ["/accuracy", "Accuracy"],
] as const;

export function Nav() {
  const here = usePathname();
  return (
    <nav aria-label="Pages">
      {PAGES.map(([path, name]) => (
        <Link key={path} href={path} aria-current={here === path ? "page" : undefined}>
          {name}
        </Link>
      ))}
    </nav>
  );
}
