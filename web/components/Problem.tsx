/** One clear sentence when something can't be shown, in the page rather than instead of it. */
export function Problem({
  title = "This isn't available",
  message,
  again,
}: {
  title?: string;
  message: string;
  /** The address to load again, when that could help. */
  again?: string;
}) {
  return (
    <div className="wrap desk">
      <div className="state" role="alert">
        <strong>{title}</strong>
        <p>{message}</p>
        {again && (
          <a className="quiet" href={again}>
            Try again
          </a>
        )}
      </div>
    </div>
  );
}
