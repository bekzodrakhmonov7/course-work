import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { Loaded } from "./loaded";

afterEach(cleanup);

describe("Loaded", () => {
  it("shows a spinner while the read loads, and not the data", () => {
    render(<Loaded resource={{ status: "loading", data: null, error: null }}>{() => "the data"}</Loaded>);
    expect(screen.getByRole("status", { name: "Loading" })).toBeTruthy();
    expect(screen.queryByText("the data")).toBeNull();
  });

  it("shows the error of a failed read", () => {
    const error = new ApiError("Failed to load the list", 500);
    render(<Loaded resource={{ status: "error", data: null, error }}>{() => "the data"}</Loaded>);
    expect(screen.getByText("Failed to load the list")).toBeTruthy();
    expect(screen.queryByText("the data")).toBeNull();
  });

  it("gives the data of a read to its children", () => {
    render(<Loaded resource={{ status: "ready", data: ["a", "b"], error: null }}>{(rows) => rows.join(" and ")}</Loaded>);
    expect(screen.getByText("a and b")).toBeTruthy();
  });
});
