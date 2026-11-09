"use client";

import { useApi } from "@/components/auth-provider";
import type { ApiClient } from "@/lib/api";

/**
 * The authenticated API client, guaranteed present. Only call below the
 * session gate (`app/(wiki)/layout.tsx`), where a session already exists;
 * `useApi()` stays the honest, nullable interface for AuthProvider, the
 * auth pages and the shell providers that render before the gate settles.
 */
export function useApiClient(): ApiClient {
  const api = useApi();
  if (!api) {
    throw new Error("useApiClient called without a session; render it below the session gate");
  }
  return api;
}
