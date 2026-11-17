import { describe, expect, it } from "vitest";
import { fakeUser } from "@/lib/api/fake";
import { activeUserOptions, userOption } from "./user-options";

describe("options for picking a user", () => {
  it("labels a user by full name and email, and by email alone when they have no name", () => {
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const nameless = fakeUser({ email: "x@example.com", full_name: null });

    expect(userOption(ann)).toEqual({ value: ann.id, label: "Ann (ann@example.com)" });
    expect(userOption(nameless)).toEqual({ value: nameless.id, label: "x@example.com" });
  });

  it("offers the active users only, in the order given", () => {
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const gone = fakeUser({ email: "gone@example.com", full_name: "Gone", is_active: false });
    const bob = fakeUser({ email: "bob@example.com", full_name: "Bob" });

    expect(activeUserOptions([ann, gone, bob]).map((o) => o.label)).toEqual([
      "Ann (ann@example.com)",
      "Bob (bob@example.com)",
    ]);
  });
});
