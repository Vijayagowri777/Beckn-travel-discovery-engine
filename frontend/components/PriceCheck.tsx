const time = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** Says whether this price was confirmed during the search or comes from an earlier check. */
export default function PriceCheck({ confirmed, checkedAt }: { confirmed?: boolean; checkedAt?: string }) {
  if (!checkedAt) return null;
  return (
    <span style={{ display: "block", fontFamily: "var(--font-body)", fontWeight: 400, fontSize: "0.7rem", color: confirmed ? "#2f6b3c" : "var(--ink-soft)", marginTop: "0.2rem" }}>
      {confirmed ? "✓ Price confirmed just now" : `Price last checked at ${time(checkedAt)}`}
    </span>
  );
}
