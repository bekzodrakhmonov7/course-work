"use client";

import { useState } from "react";
import { SettingsForm } from "@/components/settings-sections";
import { useApiClient } from "@/components/shell/use-api-client";
import { Input } from "@/components/ui/input";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { howMany } from "@/lib/deleted-pages";
import type { LinkLifetimes } from "@/lib/api";

const INVITATION_HOURS_AT_MOST = 720;
const RESET_LINK_HOURS_AT_MOST = 24;

/**
 * How long an emailed link works, for system administrators: an invitation link and a password reset link, one
 * lifetime each for the whole wiki. A change holds for links sent after it; a link sent before keeps its expiry.
 */
export function LinkLifetimesSection() {
  const lifetimesRes = useResource((api) => api.linkLifetimes.get(), [], {
    fallback: "Failed to load the link lifetimes",
  });

  return <Loaded resource={lifetimesRes}>{(lifetimes) => <LifetimesForm lifetimes={lifetimes} />}</Loaded>;
}

function LifetimesForm({ lifetimes }: { lifetimes: LinkLifetimes }) {
  const api = useApiClient();
  const [invitationTyped, setInvitationTyped] = useState(String(lifetimes.invitation_hours));
  const [resetTyped, setResetTyped] = useState(String(lifetimes.reset_link_hours));
  // The lifetimes the last save set, to say so.
  const [saved, setSaved] = useState<LinkLifetimes | null>(null);

  const save = useAsyncAction(
    async () => {
      setSaved(null);
      const invitation_hours = hoursIn(invitationTyped, INVITATION_HOURS_AT_MOST, "an invitation link");
      const reset_link_hours = hoursIn(resetTyped, RESET_LINK_HOURS_AT_MOST, "a reset link");
      setSaved(await api.linkLifetimes.set({ invitation_hours, reset_link_hours }));
    },
    { fallback: "Failed to save the link lifetimes" }
  );

  return (
    <SettingsForm
      action={save}
      said={
        saved !== null && (
          <p role="status" className="text-sm text-fg">
            A link sent from now on works for {howMany(saved.invitation_hours, "hour")} if it invites, for{" "}
            {howMany(saved.reset_link_hours, "hour")} if it resets a password.
          </p>
        )
      }
    >
      <Input
        label="Hours an invitation link works"
        type="number"
        min={1}
        max={INVITATION_HOURS_AT_MOST}
        value={invitationTyped}
        onChange={(e) => setInvitationTyped(e.target.value)}
        hint={`From 1 to ${INVITATION_HOURS_AT_MOST}. Sending an invitation again gives its new link this lifetime.`}
      />
      <Input
        label="Hours a password reset link works"
        type="number"
        min={1}
        max={RESET_LINK_HOURS_AT_MOST}
        value={resetTyped}
        onChange={(e) => setResetTyped(e.target.value)}
        hint={`From 1 to ${RESET_LINK_HOURS_AT_MOST}. A link sent before a change keeps the expiry it was sent with.`}
      />
    </SettingsForm>
  );
}

/** The whole number of hours typed, from 1 to `most`; else an error naming the link it is for. */
function hoursIn(typed: string, most: number, link: string): number {
  const hours = typed.trim() === "" ? NaN : Number(typed);
  if (!(Number.isInteger(hours) && hours >= 1 && hours <= most)) {
    throw new Error(`Enter a whole number of hours from 1 to ${most} for ${link}.`);
  }
  return hours;
}
