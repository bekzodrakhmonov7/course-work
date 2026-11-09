import { afterEach, describe, expect, it } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import { fakeHub, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { HubProvider, useHub } from "./hub-provider";
import { useHubPermissions } from "./use-hub-permissions";

function Probe() {
  const { canEditPages, canManageHub } = useHubPermissions();
  return (
    <div>
      <span data-testid="edit">{String(canEditPages)}</span>
      <span data-testid="manage">{String(canManageHub)}</span>
    </div>
  );
}

/** Stands in for the hub gate: renders the probe only once the hub is ready. */
function Gate() {
  const hub = useHub();
  return hub.status === "ready" ? <Probe /> : null;
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("useHubPermissions", () => {
  it("answers for an editor member", async () => {
    const hub = fakeHub();
    const { api, user } = signedInFakeApi({ hubs: [hub] });
    api.state.members.push({ hub_id: hub.id, user_id: user.id, role: "editor", created_at: "", updated_at: "" });

    renderWithApi(
      <HubProvider hubId={hub.id}>
        <Gate />
      </HubProvider>,
      api
    );

    expect((await screen.findByTestId("edit")).textContent).toBe("true");
    expect(screen.getByTestId("manage").textContent).toBe("false");
  });

  it("answers for a global admin who is not a member", async () => {
    const hub = fakeHub();
    const { api } = signedInFakeApi({ hubs: [hub], currentUser: fakeUser({ role: "admin" }) });

    renderWithApi(
      <HubProvider hubId={hub.id}>
        <Gate />
      </HubProvider>,
      api
    );

    expect((await screen.findByTestId("edit")).textContent).toBe("true");
    expect(screen.getByTestId("manage").textContent).toBe("true");
  });
});
