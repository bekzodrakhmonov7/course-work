"use client";

import { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { LoadedSettings, NumberSettingRow, SettingRow, SettingsForm } from "@/components/settings-sections";
import { useApiClient } from "@/components/shell/use-api-client";
import { Segmented } from "@/components/ui/segmented";
import { Switch } from "@/components/ui/switch";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import { howMany } from "@/lib/deleted-pages";
import type { TwoStepSignInSettings } from "@/lib/api";

type Requirement = TwoStepSignInSettings["requirement"];

const REQUIREMENTS: { value: Requirement; label: string }[] = [
  { value: "optional", label: "Optional" },
  { value: "required", label: "Required" },
];

/** Seven days is what the wiki starts with, offered when remembering is switched on again. */
const DAYS_OFFERED = 7;

/**
 * The wiki-wide settings of two-step sign-in, for system administrators: the two-step sign-in requirement,
 * and for how many days a browser is remembered, if at all.
 * Requiring it is refused by the server unless the system administrator has an authenticator of their own.
 */
export function TwoStepSignInSection() {
  const settingsRes = useResource((api) => api.twoStepSignIn.settings(), [], {
    fallback: "Failed to load the settings",
  });

  return <LoadedSettings resource={settingsRes}>{(settings) => <TwoStepSignInForm settings={settings} />}</LoadedSettings>;
}

function TwoStepSignInForm({ settings }: { settings: TwoStepSignInSettings }) {
  const api = useApiClient();
  const { refreshUser } = useAuth();
  // The settings as the server has them.
  const [current, setCurrent] = useState(settings);
  const [requirement, setRequirement] = useState<Requirement>(settings.requirement);
  const [remembering, setRemembering] = useState(settings.remembered_browser_days !== null);
  const [daysTyped, setDaysTyped] = useState(String(settings.remembered_browser_days ?? DAYS_OFFERED));
  const [saved, setSaved] = useState(false);

  const days = remembering ? Number(daysTyped) : null;
  const daysChanged = days !== current.remembered_browser_days;

  function show(shown: TwoStepSignInSettings) {
    setRequirement(shown.requirement);
    setRemembering(shown.remembered_browser_days !== null);
    setDaysTyped(String(shown.remembered_browser_days ?? DAYS_OFFERED));
  }

  const save = useAsyncAction(
    async () => {
      if (days !== null && !(Number.isInteger(days) && days >= 1 && days <= 30)) {
        throw new Error("Enter a whole number of days from 1 to 30.");
      }
      // Only what was changed is sent: the requirement, sent as it is, is refused to one without an authenticator.
      const changed: Partial<TwoStepSignInSettings> = {};
      if (requirement !== current.requirement) changed.requirement = requirement;
      if (daysChanged) changed.remembered_browser_days = days;
      const now = await api.twoStepSignIn.changeSettings(changed);
      setCurrent(now);
      show(now);
      setSaved(true);
      // Account settings offer turning off by what "who am I" says of the requirement.
      await refreshUser().catch(() => {});
    },
    { fallback: "Failed to save the settings" }
  );

  return (
    <SettingsForm
      action={save}
      unsaved={requirement !== current.requirement || daysChanged}
      saved={saved}
      sentence={
        days !== null && (daysTyped.trim() === "" || !Number.isFinite(days))
          ? null
          : (requirement === "required" ? "Two-step sign-in is required of every user." : "Two-step sign-in is optional.") +
            " " +
            (days === null
              ? "Browsers are not remembered: a code is asked at every sign-in."
              : `A browser is remembered for ${howMany(days, "day")}.`)
      }
      onDiscard={() => {
        show(current);
        setSaved(false);
      }}
    >
      <SettingRow label="Requirement" control="own">
        <Segmented
          label="Two-step sign-in requirement"
          options={REQUIREMENTS}
          value={requirement}
          onChange={setRequirement}
        />
      </SettingRow>
      <SettingRow label="Remember browsers" description="A remembered browser skips the code." control="own">
        <Switch label="Let users have a browser remembered" checked={remembering} onChange={setRemembering} />
      </SettingRow>
      {remembering && (
        <NumberSettingRow
          label="Remembered for"
          description="A shorter period applies to browsers already remembered too."
          unit="days"
          bounds="1 to 30"
          value={daysTyped}
          onChange={setDaysTyped}
        />
      )}
    </SettingsForm>
  );
}
