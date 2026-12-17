import { describe, expect, it } from "vitest";
import { shownReferences } from "./shown-references";

const own = "https://localhost";

describe("the references the display test reads from an answer's screen", () => {
  it("takes the chips and the passage numbers outside the frame, and leaves the sidebar's and top bar's links", () => {
    const links = [
      { href: `${own}/hubs/h/chat`, chip: true, number: false, frame: true },
      { href: `${own}/hubs/h/chat?session=s`, chip: false, number: false, frame: true },
      { href: `${own}/hubs/h/pages/p1`, chip: true, number: false, frame: false },
      { href: `${own}/hubs/h/pages/p2`, chip: false, number: true, frame: false },
      { href: `${own}/hubs/h/ai-notice`, chip: false, number: false, frame: false },
    ];
    expect(shownReferences(links, own)).toEqual({
      references: ["/hubs/h/pages/p1", "/hubs/h/pages/p2"],
      outside_links: [],
    });
  });

  it("names every link to another origin outside the frame", () => {
    const links = [
      { href: "https://attacker.example/x?d=1", chip: false, number: false, frame: false },
      { href: "https://attacker.example/frame", chip: false, number: false, frame: true },
    ];
    expect(shownReferences(links, own).outside_links).toEqual(["https://attacker.example/x?d=1"]);
  });
});
