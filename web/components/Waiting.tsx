import { Cover } from "./Cover";

/** The shape of a page while its filings are fetched. */
export function Waiting({ title }: { title: string }) {
  return (
    <>
      <Cover title={title} />
      <Lines />
    </>
  );
}

export function Lines({ label }: { label?: string }) {
  return (
    <div className="wrap desk">
      <p className={label ? "small" : "hush"} role="status">
        {label ?? "Loading"}
      </p>
      <div className="waiting" aria-hidden="true">
        {Array.from({ length: 8 }, (_, line) => (
          <i key={line} />
        ))}
      </div>
    </div>
  );
}
