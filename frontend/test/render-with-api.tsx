import { render, type RenderResult } from "@testing-library/react";
import type { ReactNode } from "react";
import { AuthProvider } from "@/components/auth-provider";
import { createFakeApi, fakeUser, type FakeApi, type FakeApiState } from "@/lib/api/fake";
import type { UserPublic } from "@/lib/api";

/**
 * A fake API with one signed-in user: the browser has their session (`currentUser` stands for its cookie),
 * so AuthProvider learns of it from who-am-I and hands the client to useApi().
 */
export function signedInFakeApi(seed: Partial<FakeApiState> = {}): { api: FakeApi; user: UserPublic } {
  const user = seed.currentUser ?? fakeUser({ email: "me@example.com" });
  const api = createFakeApi({ ...seed, users: [user, ...(seed.users ?? [])], currentUser: user });
  return { api, user };
}

export interface RenderWithApiResult extends RenderResult {
  /** Re-render new children inside the same AuthProvider. */
  rerenderWithApi: (ui: ReactNode) => void;
}

export function renderWithApi(ui: ReactNode, api: FakeApi): RenderWithApiResult {
  const wrap = (node: ReactNode) => <AuthProvider client={api}>{node}</AuthProvider>;
  const result = render(wrap(ui));
  return { ...result, rerenderWithApi: (node) => result.rerender(wrap(node)) };
}
