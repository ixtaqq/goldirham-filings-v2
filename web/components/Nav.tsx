"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Icon } from "./Icon";

const PAGES = [
  ["/", "Ask", "ask"],
  ["/compare", "Compare", "compare"],
  ["/coverage", "Coverage", "coverage"],
  ["/accuracy", "Accuracy", "accuracy"],
] as const;

/** Links in the header on a wide screen, and a tab bar under the thumb on a phone. Only one of
 *  them is ever displayed, so screen readers meet the pages once. */
export function Nav({ place }: { place: "header" | "tabs" }) {
  const here = usePathname();
  return (
    <nav className={place === "header" ? "pages" : "tabs"} aria-label="Pages">
      {PAGES.map(([path, name, icon]) => (
        <Link key={path} href={path} aria-current={here === path ? "page" : undefined}>
          {place === "tabs" && <Icon name={icon} />}
          {name}
        </Link>
      ))}
    </nav>
  );
}
