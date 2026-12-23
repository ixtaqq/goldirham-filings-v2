"use client";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <>
      <h1>This page didn&apos;t load</h1>
      <p>Nothing you did caused it. Trying again usually works.</p>
      <p>
        <button className="go" onClick={reset}>
          Try again
        </button>
      </p>
    </>
  );
}
