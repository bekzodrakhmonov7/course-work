"use client";

import { useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { useRequireAccess, WikiTopbar } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import type { TwoStepSignInSettings } from "@/lib/api";
import { canSeeAdminArea } from "@/lib/permissions";

type Requirement = TwoStepSignInSettings["requirement"];

const REQUIREMENTS: { value: Requirement; label: string }[] = [
  { value: "optional", label: "Optional: each user decides" },
  { value: "required", label: "Required of every user" },
];

/**
 * The wiki-wide settings of two-step sign-in, for system administrators: the two-step sign-in requirement,
 * and for how many days a browser is remembered, if at all.
 * Requiring it is refused by the server unless the system administrator has an authenticator of their own.
 */
export default function TwoStepSignInSettingsPage() {
  const { user } = useAuth();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  // Load nothing while the redirect is pending; a denied caller would only get a 403.
  const settingsRes = useResource((api) => api.twoStepSignIn.settings(), [], {
    fallback: "Failed to load the settings",
    enabled: allowed,
  });

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Admin", href: "/admin/users" },
          { label: "Two-step sign-in" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Two-step sign-in</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              Signing in with the password and then a code from the user&apos;s authenticator.
            </p>
          </div>

          {settingsRes.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : settingsRes.status === "error" ? (
            <ErrorBanner message={settingsRes.error.message} />
          ) : (
            <SettingsForm settings={settingsRes.data} />
          )}
        </div>
      </main>
    </>
  );
}

function SettingsForm({ settings }: { settings: TwoStepSignInSettings }) {
  const api = useApiClient();
  const { refreshUser } = useAuth();
  // The settings as the server has them.
  const [current, setCurrent] = useState(settings);
  const [requirement, setRequirement] = useState<Requirement>(settings.requirement);
  const [remembering, setRemembering] = useState(settings.remembered_browser_days !== null);
  // As typed. Seven days is what the wiki starts with, offered when remembering is switched on again.
  const [daysTyped, setDaysTyped] = useState(String(settings.remembered_browser_days ?? 7));
  // What the last save changed, to say so.
  const [saved, setSaved] = useState<Partial<TwoStepSignInSettings>>({});

  const save = useAsyncAction(
    async () => {
      setSaved({});
      const days = remembering ? Number(daysTyped) : null;
      if (days !== null && !(Number.isInteger(days) && days >= 1 && days <= 30)) {
        throw new Error("Enter a whole number of days from 1 to 30.");
      }
      // Only what was changed is sent: the requirement, sent as it is, is refused to one without an authenticator.
      const changed: Partial<TwoStepSignInSettings> = {};
      if (requirement !== current.requirement) changed.requirement = requirement;
      if (days !== current.remembered_browser_days) changed.remembered_browser_days = days;
      if (Object.keys(changed).length === 0) return;
      setCurrent(await api.twoStepSignIn.changeSettings(changed));
      setSaved(changed);
      // Account settings offer turning off by what "who am I" says of the requirement.
      await refreshUser().catch(() => {});
    },
    { fallback: "Failed to save the settings" }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-[#C3C6D7] bg-white p-6">
      <ErrorBanner message={save.error} />
      <Select
        label="Two-step sign-in requirement"
        options={REQUIREMENTS}
        value={requirement}
        onChange={(e) => setRequirement(e.target.value as Requirement)}
        hint="While it is required, a user without an authenticator can do nothing after the password but set one up, and nobody may turn their own off. Sessions already open keep working until they end."
      />
      <Checkbox
        label="Let users have a browser remembered"
        checked={remembering}
        onChange={(e) => setRemembering(e.target.checked)}
      />
      {remembering && (
        <Input
          label="Days a browser is remembered"
          type="number"
          min={1}
          max={30}
          value={daysTyped}
          onChange={(e) => setDaysTyped(e.target.value)}
          hint="From 1 to 30. A remembered browser is asked for the password and not for a code, counting from the code it was remembered with. A shorter period holds for browsers already remembered too."
        />
      )}
      {saved.requirement !== undefined && (
        <p role="status" className="text-sm text-[#0B1C30]">
          {saved.requirement === "required"
            ? "Two-step sign-in is now required of every user."
            : "Two-step sign-in is now optional."}
        </p>
      )}
      {saved.remembered_browser_days !== undefined && (
        <p role="status" className="text-sm text-[#0B1C30]">
          {saved.remembered_browser_days === null
            ? "Browsers are no longer remembered: a code is asked at every sign-in."
            : `A browser is now remembered for ${
                saved.remembered_browser_days === 1 ? "1 day" : `${saved.remembered_browser_days} days`
              }.`}
        </p>
      )}
      <Button type="submit" disabled={save.pending}>
        Save
      </Button>
    </form>
  );
}
