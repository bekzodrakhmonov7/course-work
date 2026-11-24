import type { NextConfig } from "next";
import { fixedSecurityHeaders } from "./lib/security-headers";

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/:path*`,
      },
    ];
  },
  async headers() {
    return [
      {
        // Every page and file of the web client (SR-06). What is passed on to the API under /api keeps the headers
        // the API sent; the content security policy of a page is made per response, in middleware.ts.
        source: "/((?!api/).*)",
        headers: fixedSecurityHeaders,
      },
    ];
  },
};

export default nextConfig;
