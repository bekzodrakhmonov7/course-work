import { NextResponse, type NextRequest } from "next/server";
import { builtApiAddress } from "@/lib/api/address";
import { apiOriginOutside, contentSecurityPolicy } from "@/lib/security-headers";

/**
 * Sends every page with a content security policy of its own (SR-06): a fresh nonce marks the scripts the wiki put on
 * this one response, and nothing else runs. The policy is set on the request too, where Next.js reads the nonce and
 * stamps it on its own scripts.
 */
export function middleware(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  const policy = contentSecurityPolicy({
    nonce,
    dev: process.env.NODE_ENV === "development",
    // The wiki's own API, when it is on another origin: chat answers stream straight from it (see the auth provider).
    apiOrigin: apiOriginOutside(builtApiAddress, request.nextUrl.origin),
  });

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", policy);

  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}

export const config = {
  // Not what is passed on to the API under /api, which sends headers of its own (attachment bytes a stricter policy
  // than a page's), and not the built files and resized images, which are not pages and run nothing by themselves.
  matcher: ["/((?!api/|_next/static|_next/image).*)"],
};
