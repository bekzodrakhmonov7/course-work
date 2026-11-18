"use client";

import { useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { useRequireAccess, WikiTopbar } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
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
 * The wiki-wide settings of two-step sign-in, for system administrators: the two-step sign-in requirement.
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
  const [requirement, setRequirement] = useState<Requirement>(settings.requirement);
  // What the last save set, to say so.
  const [saved, setSaved] = useState<Requirement | null>(null);

  const save = useAsyncAction(
    async () => {
      setSaved(null);
      setSaved((await api.twoStepSignIn.changeSettings({ requirement })).requirement);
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
      {saved !== null && (
        <p role="status" className="text-sm text-[#0B1C30]">
          {saved === "required"
            ? "Two-step sign-in is now required of every user."
            : "Two-step sign-in is now optional."}
        </p>
      )}
      <Button type="submit" disabled={save.pending}>
        Save
      </Button>
    </form>
  );
}
