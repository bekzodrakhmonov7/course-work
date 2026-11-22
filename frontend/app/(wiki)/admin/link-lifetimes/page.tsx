"use client";

import { useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { useRequireAccess, WikiTopbar } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import { howMany } from "@/lib/deleted-pages";
import type { LinkLifetimes } from "@/lib/api";
import { canSeeAdminArea } from "@/lib/permissions";

const INVITATION_HOURS_AT_MOST = 720;
const RESET_LINK_HOURS_AT_MOST = 24;

/**
 * How long an emailed link works, for system administrators: an invitation link and a password reset link, one
 * lifetime each for the whole wiki. A change holds for links sent after it; a link sent before keeps its expiry.
 */
export default function LinkLifetimesPage() {
  const { user } = useAuth();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  // Load nothing while the redirect is pending; a denied caller would only get a 403.
  const lifetimesRes = useResource((api) => api.linkLifetimes.get(), [], {
    fallback: "Failed to load the link lifetimes",
    enabled: allowed,
  });
  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Admin", href: "/admin/users" },
          { label: "Link lifetimes" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Link lifetimes</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              For how many hours a link the wiki emails works: the link of an invitation and the link that resets a
              forgotten password.
            </p>
          </div>

          {lifetimesRes.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : lifetimesRes.status === "error" ? (
            <ErrorBanner message={lifetimesRes.error.message} />
          ) : (
            <LifetimesForm lifetimes={lifetimesRes.data} />
          )}
        </div>
      </main>
    </>
  );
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

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-[#C3C6D7] bg-white p-6">
      <ErrorBanner message={save.error} />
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
      {saved !== null && (
        <p role="status" className="text-sm text-[#0B1C30]">
          A link sent from now on works for {howMany(saved.invitation_hours, "hour")} if it invites, for{" "}
          {howMany(saved.reset_link_hours, "hour")} if it resets a password.
        </p>
      )}
      <Button type="submit" disabled={save.pending}>
        Save
      </Button>
    </form>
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
