import type { NextConfig } from "next";
import { apiProxyRules, builtApiAddress } from "./lib/api/address";
import { fixedSecurityHeaders } from "./lib/security-headers";

/**
 * The screens of the administration that each held one wiki-wide setting, and the section of a settings screen that
 * holds it now, so that a bookmark of one still leads to it.
 */
const MOVED_SETTINGS: [from: string, to: string][] = [
  ["two-step-sign-in", "sign-in-settings#two-step-sign-in"],
  ["password-rule", "sign-in-settings#password-rule"],
  ["sessions", "sign-in-settings#sessions"],
  ["lockout", "sign-in-settings#lockout"],
  ["request-limit", "sign-in-settings#request-limit"],
  ["mail", "mail-settings#mail"],
  ["link-lifetimes", "mail-settings#link-lifetimes"],
  ["link-interval", "mail-settings#link-interval"],
  ["period-of-restoring", "content-settings#period-of-restoring"],
  ["question-records-period", "content-settings#question-records"],
  ["attachment-limits", "content-settings#attachment-limits"],
  ["assistant", "assistant-settings#assistant"],
  ["usage-limits", "assistant-settings#usage-limits"],
  ["indexing-settings", "assistant-settings#indexing-settings"],
];

const nextConfig: NextConfig = {
  // The build leaves a server of its own with only the files it needs, which is what the web client image holds
  // (Dockerfile).
  output: "standalone",
  async redirects() {
    return MOVED_SETTINGS.map(([from, to]) => ({
      source: `/admin/${from}`,
      destination: `/admin/${to}`,
      permanent: false,
    }));
  },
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
