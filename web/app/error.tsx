"use client";

import { Cover } from "@/components/Cover";

export default function ErrorPage({ retry }: { retry: () => void }) {
  return (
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
  );
}
