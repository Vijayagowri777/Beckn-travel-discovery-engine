/**
 * Reads Beckn Core 1.1.0 orders. Bookings saved by earlier versions of this
 * project keep `start`/`end` and `state`, so both forms are accepted.
 */
type StopTime = { timestamp?: string; range?: { start?: string } };

export interface BecknStop {
  type?: string;
  location?: { descriptor?: { name?: string } };
  time?: StopTime;
}

export interface BecknFulfillment {
  type?: string;
  stops?: BecknStop[];
  /** Earlier saved bookings only. */
  start?: BecknStop;
  /** Earlier saved bookings only. */
  end?: BecknStop;
}

type Edge = "start" | "end";

export function stopTimestamp(fulfillment: BecknFulfillment | undefined, edge: Edge): string {
  const stop = fulfillment?.stops?.find((entry) => entry.type === edge.toUpperCase()) ?? fulfillment?.[edge];
  return stop?.time?.timestamp || stop?.time?.range?.start || "";
}

export function providerOrderState(
  order: { type?: string; status?: string; state?: string } | undefined,
): string {
  if (order?.status === "ACTIVE") return "CONFIRMED";
  if (order?.status === "CANCELLED") return "CANCELLED";
  if (order?.type === "DRAFT") return "INITIALIZED";
  return order?.state ?? "";
}
