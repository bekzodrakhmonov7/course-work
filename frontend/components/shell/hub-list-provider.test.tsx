import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { fakeHub } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { HubListProvider, useHubs } from "./hub-list-provider";

function Probe() {
  const { hubs, status, add } = useHubs();
  return (
    <div>
      <span data-testid="status">{status}</span>
      <span data-testid="hubs">{hubs.map((h) => h.name).join(",")}</span>
      <button onClick={() => add(fakeHub({ name: "Fresh" }))}>add</button>
    </div>
  );
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("HubListProvider", () => {
  it("loads the hub list once the session exists", async () => {
    const { api } = signedInFakeApi({ hubs: [fakeHub({ name: "Alpha" }), fakeHub({ name: "Beta" })] });
    renderWithApi(
      <HubListProvider>
        <Probe />
      </HubListProvider>,
      api
    );
    expect((await screen.findByText("ready")).textContent).toBe("ready");
    expect(screen.getByTestId("hubs").textContent).toBe("Alpha,Beta");
  });

  it("add puts a new hub first without refetching", async () => {
    const { api } = signedInFakeApi({ hubs: [fakeHub({ name: "Alpha" })] });
    renderWithApi(
      <HubListProvider>
        <Probe />
      </HubListProvider>,
      api
    );
    await screen.findByText("ready");
    fireEvent.click(screen.getByText("add"));
    expect(screen.getByTestId("hubs").textContent).toBe("Fresh,Alpha");
  });
});
