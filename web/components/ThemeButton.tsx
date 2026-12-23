"use client";

import { Icon } from "./Icon";

/** Runs before the first paint, so the page never flashes the wrong colours. It follows the
 *  device until the visitor chooses. */
export const THEME_SCRIPT = `(function(){var d=document.documentElement,m=matchMedia("(prefers-color-scheme: dark)");
function set(){var t=null;try{t=localStorage.getItem("theme")}catch(e){}
d.dataset.theme=t==="light"||t==="dark"?t:m.matches?"dark":"light"}
set();m.addEventListener("change",set)})()`;

export function ThemeButton() {
  function change() {
    const page = document.documentElement;
    const next = page.dataset.theme === "dark" ? "light" : "dark";
    page.dataset.theme = next;
    try {
      localStorage.setItem("theme", next);
    } catch {
      // Private windows may refuse storage. The choice then lasts until the page closes.
    }
  }
  return (
    <button type="button" className="theme" onClick={change} aria-label="Switch between light and dark">
      <Icon name="moon" className="moon" />
      <Icon name="sun" className="sun" />
    </button>
  );
}
