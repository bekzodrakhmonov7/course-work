import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { PasswordRequirements } from "./password-requirements";

afterEach(cleanup);

const RULE = { shortest: 12, longest: 128 };
const LENGTH = "12 to 128 characters long";
const EMAIL = "Does not contain your email address";
const NAME = "Does not contain your name";
const UNSAFE = "Is not on the list of unsafe passwords (checked when you submit)";

/** Whether the requirement with this text shows as met, unmet or not judged yet. */
const stateOf = (text: string) => screen.getByText(text).closest("li")!.getAttribute("data-state");

const maria = { email: "Maria.Petrova@example.com", name: "Maria Petrova" };

describe("PasswordRequirements", () => {
  it("judges nothing before the person types", () => {
    render(<PasswordRequirements rule={RULE} password="" {...maria} />);

    expect([LENGTH, EMAIL, NAME, UNSAFE].map(stateOf)).toEqual(["pending", "pending", "pending", "pending"]);
  });

  it("shows the length as unmet until the password is 12 characters long", () => {
    const { rerender } = render(<PasswordRequirements rule={RULE} password="elevenchars" {...maria} />);
    expect(stateOf(LENGTH)).toBe("unmet");

    rerender(<PasswordRequirements rule={RULE} password="twelve-chars" {...maria} />);
    expect(stateOf(LENGTH)).toBe("met");

    rerender(<PasswordRequirements rule={RULE} password={"k".repeat(129)} {...maria} />);
    expect(stateOf(LENGTH)).toBe("unmet");
  });

  it("shows a password that contains the part of the address before the @ as unmet, whatever the letter case", () => {
    // The name shares no word with the address, so only the address is found in the password.
    render(<PasswordRequirements rule={RULE} password="river-maria.PETROVA-stone" {...maria} name="Anna Sokolova" />);

    expect(stateOf(EMAIL)).toBe("unmet");
    expect(stateOf(NAME)).toBe("met");
  });

  it("shows a password that contains the name as unmet, whatever the letter case", () => {
    // The address shares no word with the name, so only the name is found in the password.
    render(<PasswordRequirements rule={RULE} password="river-MARIA petrova-stone" {...maria} email="mp@example.com" />);

    expect(stateOf(NAME)).toBe("unmet");
    expect(stateOf(EMAIL)).toBe("met");
  });

  it("leaves the list of unsafe passwords unjudged until the API refuses the password for it", () => {
    const { rerender } = render(<PasswordRequirements rule={RULE} password="QwertyUiop123" {...maria} />);
    expect(stateOf(UNSAFE)).toBe("pending");
    expect([LENGTH, EMAIL, NAME].map(stateOf)).toEqual(["met", "met", "met"]);

    rerender(<PasswordRequirements rule={RULE} password="QwertyUiop123" {...maria} refused="unsafe" />);
    expect(screen.queryByText(UNSAFE)).toBeNull();
    expect(stateOf("Is on the list of unsafe passwords, choose another one")).toBe("unmet");
  });

  it("leaves the email address and the name unjudged where the page does not know them", () => {
    // A page opened from a link does not know whose password it is.
    render(<PasswordRequirements rule={RULE} password="river-stone-lantern" />);

    expect(stateOf(`${EMAIL} (checked when you submit)`)).toBe("pending");
    expect(stateOf(`${NAME} (checked when you submit)`)).toBe("pending");
    expect(stateOf(LENGTH)).toBe("met");
  });

  it("judges the part it knows and leaves the other unjudged", () => {
    // The page that accepts an invitation knows the name being typed, not the invited address.
    render(<PasswordRequirements rule={RULE} password="river-maria petrova-stone" name="Maria Petrova" />);

    expect(stateOf(NAME)).toBe("unmet");
    expect(stateOf(`${EMAIL} (checked when you submit)`)).toBe("pending");
  });

  it("shows as unmet the requirement the API named even where the page could not judge it", () => {
    render(<PasswordRequirements rule={RULE} password="river-maria.petrova-stone" refused="contains_email" />);

    expect(stateOf(EMAIL)).toBe("unmet");
    expect(stateOf(`${NAME} (checked when you submit)`)).toBe("pending");
  });

  it("counts a user without a name as known: there is no name for the password to contain", () => {
    render(<PasswordRequirements rule={RULE} password="river-stone-lantern" email="maria@example.com" name={null} />);

    expect(stateOf(NAME)).toBe("met");
  });

  it("leaves the length unjudged until the lengths in force are known, unless the API refused it", () => {
    const { rerender } = render(<PasswordRequirements rule={null} password="short" {...maria} />);
    expect(stateOf("Is the right length (checked when you submit)")).toBe("pending");

    rerender(<PasswordRequirements rule={null} password="short" {...maria} refused="too_short" />);
    expect(stateOf("Is not the right length")).toBe("unmet");
  });
});
