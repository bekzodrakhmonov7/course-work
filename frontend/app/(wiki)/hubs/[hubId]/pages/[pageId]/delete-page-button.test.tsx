import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { DeletePageButton } from "./delete-page-button";

afterEach(cleanup);

describe("DeletePageButton", () => {
  it("runs onConfirm only after the confirmation step", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    render(<DeletePageButton onConfirm={onConfirm} />);

    fireEvent.click(screen.getByTitle("Delete page"));
    expect(onConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("backs out on Cancel without calling onConfirm", () => {
    const onConfirm = vi.fn();
    render(<DeletePageButton onConfirm={onConfirm} />);

    fireEvent.click(screen.getByTitle("Delete page"));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(onConfirm).not.toHaveBeenCalled();
    expect(screen.getByTitle("Delete page")).toBeTruthy();
  });

  it("shows the reason when the delete is rejected and returns to the icon", async () => {
    const onConfirm = vi.fn().mockRejectedValue(new ApiError("Insufficient hub role", 403));
    render(<DeletePageButton onConfirm={onConfirm} />);

    fireEvent.click(screen.getByTitle("Delete page"));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Insufficient hub role");
    expect(screen.getByTitle("Delete page")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
  });

  it("clears the previous error on the next attempt", async () => {
    const onConfirm = vi.fn().mockRejectedValueOnce(new Error("Server error")).mockResolvedValueOnce(undefined);
    render(<DeletePageButton onConfirm={onConfirm} />);

    fireEvent.click(screen.getByTitle("Delete page"));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await screen.findByRole("alert");

    fireEvent.click(screen.getByTitle("Delete page"));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });
});
