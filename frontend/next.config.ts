import type { NextConfig } from "next";
import { apiProxyRules, builtApiAddress } from "./lib/api/address";
import { fixedSecurityHeaders } from "./lib/security-headers";

const nextConfig: NextConfig = {
  async rewrites() {
    return apiProxyRules(builtApiAddress);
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
