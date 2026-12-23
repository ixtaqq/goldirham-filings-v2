"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";

const useBeforePaint = typeof window === "undefined" ? useEffect : useLayoutEffect;

/** The gold thread. It runs from the open sentence into the margin of the filing page, then down
 *  beside the marked words. It is drawn over the answer and read by nobody: the button and the
 *  page already say the same thing in words. Its parent is the answer it is drawn over. */
export function Thread({ tied }: { tied: number | null }) {
  const drawing = useRef<SVGSVGElement>(null);
  const [paths, setPaths] = useState<string[]>([]);

  useBeforePaint(() => {
    const root = drawing.current?.parentElement;
    if (!root || tied === null) return setPaths([]);
    let waiting = 0;
    const measure = () => {
      waiting = 0;
      const next = trace(root);
      setPaths((now) => (now.join() === next.join() ? now : next));
    };
    const soon = () => {
      waiting ||= requestAnimationFrame(measure);
    };
    measure();
    const sizes = new ResizeObserver(soon);
    sizes.observe(root);
    for (const sheet of root.querySelectorAll(".proof:not([hidden]) .sheet")) sizes.observe(sheet);
    // The page beside the answer sticks to the window on a wide screen, so scrolling moves it.
    addEventListener("scroll", soon, { passive: true });
    document.fonts?.ready.then(soon);
    return () => {
      sizes.disconnect();
      removeEventListener("scroll", soon);
      cancelAnimationFrame(waiting);
    };
  }, [tied]);

  return (
    <svg className="thread" ref={drawing} aria-hidden="true">
      {tied !== null &&
        paths.map((d, n) => <path key={`${tied}-${n}`} d={d} pathLength={1} />)}
    </svg>
  );
}

function trace(root: HTMLElement): string[] {
  const claim = root.querySelector(".claim[data-open]");
  const button = claim?.querySelector(".see");
  const knot = claim?.querySelector(".knot");
  const box = root.getBoundingClientRect();
  const paths: string[] = [];
  const sheets = root.matches(".sheet") ? [root] : (claim?.querySelectorAll<HTMLElement>(".sheet") ?? []);
  for (const sheet of sheets) {
    const marks = [...sheet.querySelectorAll("mark")];
    const first = marks[0]?.getClientRects()[0];
    const last = [...(marks.at(-1)?.getClientRects() ?? [])].at(-1);
    const print = sheet.querySelector(".print");
    if (!first || !last || !print) continue;
    const page = sheet.getBoundingClientRect();
    const margin = Number.parseFloat(getComputedStyle(print).paddingLeft);
    let bar = Math.round(page.left + margin * 0.5 - box.left);
    const top = Math.round(first.top + 2 - box.top);
    const bottom = Math.round(last.bottom - 2 - box.top);
    if (!button || !knot) {
      paths.push(corners([[bar, top], [bar, bottom]]));
      continue;
    }
    const from = button.getBoundingClientRect();
    if (page.left > from.right) {
      // Beside: across the gap, in at the nearer end of the quote, then along it.
      const y = Math.round(from.top + from.height / 2 - box.top);
      const start = Math.round(from.right - box.left);
      const turn = Math.round(page.left - box.left - 24);
      const oneLine = bottom - top < 40;
      const middle = Math.round((top + bottom) / 2);
      const [near, far] = Math.abs(y - top) < Math.abs(y - bottom) ? [top, bottom] : [bottom, top];
      paths.push(
        corners(
          oneLine
            ? [[start, y], [turn, y], [turn, middle], [bar + 10, middle]]
            : [[start, y], [turn, y], [turn, near], [bar, near], [bar, far]],
        ),
      );
    } else {
      // Below: straight down the margin.
      const tie = knot.getBoundingClientRect();
      const x = Math.round(tie.left + tie.width / 2 - box.left);
      if (Math.abs(x - bar) < 8) bar = x;
      paths.push(corners([[x, Math.round(tie.bottom - box.top)], [x, top], [bar, top], [bar, bottom]]));
    }
  }
  return paths;
}

/** A line through these points, with its corners rounded. */
function corners(points: [number, number][]): string {
  const path = points.filter(([x, y], n) => n === 0 || x !== points[n - 1]![0] || y !== points[n - 1]![1]);
  let d = `M${path[0]}`;
  for (let n = 1; n < path.length - 1; n++) {
    const [px, py] = path[n - 1]!;
    const [x, y] = path[n]!;
    const [nx, ny] = path[n + 1]!;
    const r = Math.min(12, Math.hypot(x - px, y - py) / 2, Math.hypot(nx - x, ny - y) / 2);
    d += `L${x - Math.sign(x - px) * r},${y - Math.sign(y - py) * r}`;
    d += `Q${x},${y} ${x + Math.sign(nx - x) * r},${y + Math.sign(ny - y) * r}`;
  }
  return `${d}L${path.at(-1)}`;
}
