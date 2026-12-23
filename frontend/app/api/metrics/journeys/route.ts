import { forwardBookingRequest } from "@/lib/serverBackend";

export async function GET(request: Request) {
  return forwardBookingRequest(request, "/api/metrics/journeys");
}
