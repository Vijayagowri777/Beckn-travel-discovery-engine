import { NextResponse, type NextRequest } from "next/server";
import { forwardAuthRequest } from "@/lib/serverBackend";

const ACCESS_COOKIES = ["tde_access_token", "__Host-tde_access_token"];
const REFRESH_COOKIES = ["tde_refresh_token", "__Host-tde_refresh_token"];

/**
 * Renews a sign-in before a page or API call runs. The browser drops the access
 * cookie after 15 minutes, and server-rendered pages and download links cannot
 * retry on their own the way requestJson does.
 */
export async function proxy(request: NextRequest) {
  const { cookies } = request;
  const csrfToken = cookies.get("tde_csrf")?.value;
  if (
    ACCESS_COOKIES.some((name) => cookies.has(name)) ||
    !REFRESH_COOKIES.some((name) => cookies.has(name)) ||
    !csrfToken
  ) {
    return NextResponse.next();
  }

  const renewed = await forwardAuthRequest(
    new Request(request.url, {
      headers: {
        cookie: request.headers.get("cookie") ?? "",
        origin: request.nextUrl.origin,
        "x-csrf-token": csrfToken,
      },
    }),
    "/api/auth/refresh",
    {},
  );
  const setCookies = renewed.headers.getSetCookie();
  if (!renewed.ok || !setCookies.length) return NextResponse.next();

  // This request needs the new cookie too, not only the browser's next one.
  const headers = new Headers(request.headers);
  headers.set(
    "cookie",
    [request.headers.get("cookie"), ...setCookies.map((cookie) => cookie.split(";", 1)[0])].join("; "),
  );
  const response = NextResponse.next({ request: { headers } });
  for (const cookie of setCookies) response.headers.append("Set-Cookie", cookie);
  return response;
}

export const config = {
  // Sign-in, sign-out and renewal itself manage these cookies directly.
  matcher: ["/((?!api/auth/|_next/|.*\\.(?:ico|png|jpg|jpeg|svg|webp)$).*)"],
};
