import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { useAuth } from "@/components/auth-provider";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import AdminLayout from "./layout";

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
});

/** The session gate of `(wiki)/layout.tsx`: what is below it renders once the signed-in user is known. */
function SessionGate({ children }: { children: ReactNode }) {
  return useAuth().user ? <>{children}</> : null;
}

/** A screen of the administration that says when it renders, and so when it would load what it shows. */
const load = vi.fn();
function Screen() {
  load();
  return <p>the screen</p>;
}

describe("the administration's gate", () => {
  it("shows a system administrator the screen", async () => {
    const { api } = signedInFakeApi({ currentUser: fakeUser({ role: "admin" }) });
    renderWithApi(
      <SessionGate>
        <AdminLayout>
          <Screen />
        </AdminLayout>
      </SessionGate>,
      api
    );

    expect(await screen.findByText("the screen")).toBeTruthy();
    expect(replace).not.toHaveBeenCalled();
  });

  it("sends anyone else to the dashboard, and the screen never renders to load anything", async () => {
    load.mockClear();
    const { api } = signedInFakeApi({ currentUser: fakeUser({ role: "user" }) });
    renderWithApi(
      <SessionGate>
        <AdminLayout>
          <Screen />
        </AdminLayout>
      </SessionGate>,
      api
    );

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(screen.queryByText("the screen")).toBeNull();
    expect(load).not.toHaveBeenCalled();
  });
});
