import DOMPurify from "dompurify";
import { sanitizeConfig } from "./content-schema";

// Defense in depth: the backend (nh3 in course_work/services/pages/_content.py) is
// authoritative; both derive from the content schema in ./content-schema.ts.

/** Sanitise page HTML into a detached fragment the renderer can walk. Needs a DOM. */
export function sanitizeToFragment(html: string): DocumentFragment {
  const fragment = DOMPurify.sanitize(html, {
    ...sanitizeConfig,
    ALLOW_DATA_ATTR: false,
    RETURN_DOM_FRAGMENT: true,
  });
  // DOMPurify gives nothing where it cannot sanitise: then nothing is shown, never the HTML as it came.
  return fragment ?? document.createDocumentFragment();
}
