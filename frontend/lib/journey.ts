/* One random ID per visit, so completed bookings can be compared with searches.
   It holds no personal data and changes after 30 minutes without a search
   (keep in step with JOURNEY_IDLE_MINUTES in the backend). */
const STORAGE_KEY = "tde_journey";
const IDLE_MS = 30 * 60 * 1000;

let current = { id: "", usedAt: 0 };

function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

export function journeyId(): string {
  try {
    const saved = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? "null");
    if (typeof saved?.id === "string" && typeof saved?.usedAt === "number") current = saved;
  } catch {
    /* Storage is blocked or damaged; keep the ID in memory for this page. */
  }
  const now = Date.now();
  current = { id: current.id && now - current.usedAt < IDLE_MS ? current.id : newId(), usedAt: now };
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(current));
  } catch {
    /* See above. */
  }
  return current.id;
}
