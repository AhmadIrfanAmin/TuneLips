export type BadgeTone = "ok" | "fail" | "pending" | "active";

interface StatusBadgeProps {
  tone: BadgeTone;
  label: string;
}

/** A small coloured status label. */
export function StatusBadge({ tone, label }: StatusBadgeProps) {
  return <span className={`badge badge--${tone}`}>{label}</span>;
}
