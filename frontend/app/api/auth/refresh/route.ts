import { forwardAuthRequest } from "@/lib/serverBackend";

export async function POST(request: Request) {
  const response = await forwardAuthRequest(request, "/api/auth/refresh", {});
  response.headers.set("Cache-Control", "no-store");
  return response;
}
