"use client";

import "./styles/base.css";
import "./styles/shell.css";
import "./styles/compare.css";
import { Cover } from "@/components/Cover";

/** Only seen when the frame of the site itself fails, so it brings its own. */
export default function GlobalError({ retry }: { retry: () => void }) {
  return (
    <html lang="en">
      <body>
        <title>This page didn&apos;t load</title>
        <main>
          <Cover
            title="This page didn't load"
            lead="Nothing you did caused it. Trying again usually works."
          >
            <p className="after">
              <button type="button" className="go light" onClick={retry}>
                Try again
              </button>
            </p>
          </Cover>
        </main>
      </body>
    </html>
  );
}
