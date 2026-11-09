"use client";

import { useCallback, useRef, useState } from "react";
import { describeError } from "@/lib/api";

export interface AsyncActionOptions {
  /** Message shown when the rejection carries no usable text. */
  fallback: string;
}

export interface AsyncAction<Args extends unknown[]> {
  /** Runs the action. Resolves `true` on success, `false` when it failed or was already running. */
  run: (...args: Args) => Promise<boolean>;
  pending: boolean;
  /** Human-readable text of the last failure, or "" when there is none. */
  error: string;
  /** Clears `error`. */
  reset: () => void;
}

/**
 * One async handler → one save-state machine: pending flag, re-entry guard,
 * and the thrown value normalised through `describeError`.
 *
 * This is the seam every form in the UI shares. Callers keep only their
 * fields and the single `api.*` call; the hook owns everything that used to
 * be copied between modals (`submitting`, `setError`, the `finally`).
 */
export function useAsyncAction<Args extends unknown[]>(
  fn: (...args: Args) => void | Promise<void>,
  { fallback }: AsyncActionOptions
): AsyncAction<Args> {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  // Ref, not state: a second `run` in the same tick must see the first one.
  const inFlight = useRef(false);
  const fnRef = useRef(fn);
  fnRef.current = fn;

  const run = useCallback(
    async (...args: Args) => {
      if (inFlight.current) return false;
      inFlight.current = true;
      setPending(true);
      setError("");
      try {
        await fnRef.current(...args);
        return true;
      } catch (err) {
        setError(describeError(err, fallback));
        return false;
      } finally {
        inFlight.current = false;
        setPending(false);
      }
    },
    [fallback]
  );

  const reset = useCallback(() => setError(""), []);

  return { run, pending, error, reset };
}
