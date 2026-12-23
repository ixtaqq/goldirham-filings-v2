const PATHS = {
  ask: "M4 5.5h16v10.5H10.5L6 19.5V16H4zM8 9.2h8M8 12.3h5",
  compare: "M4 4h7v13H4zM13 7h7v13h-7zM6.3 8h2.4M6.3 11h2.4M15.3 11h2.4M15.3 14h2.4",
  coverage: "M4 6h16M4 12h16M4 18h16M7 4v4M13 4v4M10 10v4M17 10v4M7 16v4M15 16v4",
  accuracy: "M4 17a8 8 0 1 1 16 0M12 17l4-5.5M4 17h2.2M17.8 17H20M12 9v2",
  out: "M9 6H5v13h13v-4M13 5h6v6M19 5l-9 9",
  right: "M5 12h14M13 6l6 6-6 6",
  chevron: "M9 6l6 6-6 6",
  check: "M5 12.5l4.5 4.5L19 7.5",
  copy: "M8 8h11v12H8zM5 16V4h11",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M18.7 5.3l-1.4 1.4M6.7 17.3l-1.4 1.4",
  moon: "M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z",
} as const;

export function Icon({ name, className = "" }: { name: keyof typeof PATHS; className?: string }) {
  return (
    <svg className={`icon ${className}`} viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

/** A filing page with one line marked. */
export function Mark() {
  return (
    <svg viewBox="0 0 22 26" aria-hidden="true">
      <path d="M0 0h22v26H0z" fill="#fff" />
      <path d="M4 6h14M4 20h9" stroke="#38203a" strokeWidth="2" />
      <path d="M4 10.5h14v5H4z" fill="#ffd23f" />
    </svg>
  );
}
