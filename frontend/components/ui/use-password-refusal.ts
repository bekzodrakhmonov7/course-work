"use client";

import { useState } from "react";
import { isApiError } from "@/lib/api";

/**
 * Remembers the password the API refused and the requirement it named, for a
 * form that shows `PasswordRequirements`. Call `note` with whatever the
 * submit threw; pass `requirementFor(password)` as the list's `refused`: it
 * is the requirement while the field still holds the refused password, and
 * `null` once the person edits it.
 */
export function usePasswordRefusal() {
  const [refusal, setRefusal] = useState<{ password: string; requirement: string } | null>(null);

  return {
    note(error: unknown, password: string) {
      if (isApiError(error) && error.code === "password_refused" && error.requirement) {
        setRefusal({ password, requirement: error.requirement });
      }
    },
    requirementFor: (password: string) => (refusal?.password === password ? refusal.requirement : null),
  };
}
