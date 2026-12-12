"use client";

import { useState, type FormEvent } from "react";
import { AdminScreenFrame } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { howMany } from "@/lib/deleted-pages";
import type { SessionTimes } from "@/lib/api";

/**
 * How long a session lasts, for system administrators: the minutes it lasts unused and the hours it lasts at most, for
 * the whole wiki. A change holds for every session at its next request, those open included. The bounds are the
 * server's: a value outside them is refused with its sentence.
 */
export default function SessionsPage() {
  const timesRes = useResource((api) => api.sessionTimes.get(), [], {
    fallback: "Failed to load the session times",
  });

  return (
    <AdminScreenFrame
      segment="sessions"
      intro="How long a signed-in browser stays signed in: it is signed out after some time unused, and some time after sign-in however used."
    >
      <Loaded resource={timesRes}>{(times) => <TimesForm times={times} />}</Loaded>
    </AdminScreenFrame>
  );
}

function TimesForm({ times }: { times: SessionTimes }) {
  const api = useApiClient();
  const [idleTyped, setIdleTyped] = useState(String(times.idle_minutes));
  const [lifetimeTyped, setLifetimeTyped] = useState(String(times.lifetime_hours));
  // The times the last save set, to say so.
  const [saved, setSaved] = useState<SessionTimes | null>(null);

  const save = useAsyncAction(
    async () => {
      setSaved(null);
      // Sent as typed: an empty or a fractional number is the server's to refuse.
      setSaved(await api.sessionTimes.set({ idle_minutes: typedNumber(idleTyped), lifetime_hours: typedNumber(lifetimeTyped) }));
    },
    { fallback: "Failed to save the session times" }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-line bg-white p-6">
      <ErrorBanner message={save.error} />
      <Input
        label="Minutes a session lasts unused"
        type="number"
        min={1}
        value={idleTyped}
        onChange={(e) => setIdleTyped(e.target.value)}
        hint="A browser without a request for this long is signed out."
      />
      <Input
        label="Hours a session lasts at most"
        type="number"
        min={1}
        value={lifetimeTyped}
        onChange={(e) => setLifetimeTyped(e.target.value)}
        hint="Counted from sign-in, however the session is used. 7 days at most."
      />
      {saved !== null && (
        <p role="status" className="text-sm text-fg">
          Every session, those open included, now ends after {howMany(saved.idle_minutes, "minute")} unused or{" "}
          {howMany(saved.lifetime_hours, "hour")} after sign-in.
        </p>
      )}
      <Button type="submit" disabled={save.pending}>
        Save
      </Button>
    </form>
  );
}

function typedNumber(typed: string): number {
  return Number(typed.trim() === "" ? NaN : typed);
}
