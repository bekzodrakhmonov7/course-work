"use client";

import { useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { AdminScreenFrame } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Loaded } from "@/components/ui/loaded";
import { Select } from "@/components/ui/select";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import type { MailSettings, MailSettingsChange, MailTestOutcome } from "@/lib/api";

const TLS_MODES: { value: MailSettings["tls"]; label: string }[] = [
  { value: "none", label: "None: in the clear" },
  { value: "starttls", label: "STARTTLS: upgraded after connecting (usually port 587)" },
  { value: "tls", label: "TLS: encrypted from the start (usually port 465)" },
];

/**
 * The mail server the wiki sends invitations and emailed links through, for system administrators. The password is
 * never shown, only whether it is set. A change holds from the next mail sent; a test mail checks the settings in
 * force. The bounds are the server's: a value outside them is refused with its sentence.
 */
export default function MailSettingsPage() {
  const settingsRes = useResource((api) => api.mailSettings.get(), [], {
    fallback: "Failed to load the mail settings",
  });

  return (
    <AdminScreenFrame
      segment="mail"
      intro="The mail server invitations, reset links and unlock links are sent through. Without one nobody can be invited."
    >
      <Loaded resource={settingsRes}>
        {(settings) => (
          <>
            <MailForm settings={settings} />
            <TestMail />
          </>
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}

function MailForm({ settings }: { settings: MailSettings }) {
  const api = useApiClient();
  const [current, setCurrent] = useState(settings);
  const [host, setHost] = useState(settings.host);
  const [port, setPort] = useState(String(settings.port));
  const [tls, setTls] = useState(settings.tls);
  const [username, setUsername] = useState(settings.username ?? "");
  const [password, setPassword] = useState("");
  const [clearPassword, setClearPassword] = useState(false);
  const [timeoutTyped, setTimeoutTyped] = useState(String(settings.timeout_seconds));
  const [sender, setSender] = useState(settings.sender);
  const [saved, setSaved] = useState(false);

  const save = useAsyncAction(
    async () => {
      setSaved(false);
      // Sent as typed: an empty or a fractional number is the server's to refuse.
      const change: MailSettingsChange = {
        host,
        port: Number(port.trim() === "" ? NaN : port),
        tls,
        username: username === "" ? null : username,
        timeout_seconds: Number(timeoutTyped.trim() === "" ? NaN : timeoutTyped),
        sender,
      };
      // Left out, the password stays as it is.
      if (clearPassword) change.password = null;
      else if (password !== "") change.password = password;
      setCurrent(await api.mailSettings.set(change));
      setPassword("");
      setClearPassword(false);
      setSaved(true);
    },
    { fallback: "Failed to save the mail settings" }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-line bg-white p-6">
      <ErrorBanner message={save.error} />
      <Input label="Host" value={host} onChange={(e) => setHost(e.target.value)} />
      <Input label="Port" type="number" min={1} value={port} onChange={(e) => setPort(e.target.value)} />
      <Select
        label="TLS mode"
        options={TLS_MODES}
        value={tls}
        onChange={(e) => setTls(e.target.value as MailSettings["tls"])}
        hint="The mail server's certificate is checked whenever the connection is encrypted."
      />
      <Input
        label="User name"
        value={username}
        onChange={(e) => setUsername(e.target.value)}
        hint="Leave empty for a server that takes mail without signing in."
      />
      <p className="text-sm text-fg">{current.password_set ? "The password is set." : "The password is not set."}</p>
      <Input
        label="New password"
        type="password"
        autoComplete="new-password"
        value={password}
        disabled={clearPassword}
        onChange={(e) => setPassword(e.target.value)}
        hint="Leave empty to keep the password as it is. It is never shown again."
      />
      {current.password_set && (
        <Checkbox
          label="Clear the password"
          checked={clearPassword}
          onChange={(e) => setClearPassword(e.target.checked)}
        />
      )}
      <Input
        label="Timeout in seconds"
        type="number"
        min={1}
        value={timeoutTyped}
        onChange={(e) => setTimeoutTyped(e.target.value)}
        hint="How long the wiki waits for the mail server before sending fails."
      />
      <Input
        label="Sender address"
        value={sender}
        onChange={(e) => setSender(e.target.value)}
        hint="The address the wiki's mail comes from, as in Wiki <wiki@example.com>."
      />
      {saved && (
        <p role="status" className="text-sm text-fg">
          Saved. The next mail is sent with these settings.
        </p>
      )}
      <Button type="submit" disabled={save.pending}>
        Save
      </Button>
    </form>
  );
}

function TestMail() {
  const api = useApiClient();
  const { user } = useAuth();
  const [outcome, setOutcome] = useState<MailTestOutcome | null>(null);

  const send = useAsyncAction(
    async () => {
      setOutcome(null);
      setOutcome(await api.mailSettings.sendTestMail());
    },
    { fallback: "Failed to send the test mail" }
  );

  return (
    <section className="mt-6 max-w-md space-y-4 rounded-lg border border-line bg-white p-6">
      <ErrorBanner message={send.error} />
      <p className="text-sm text-fg">Sends a mail to your own address with the settings saved, to check that they work.</p>
      {outcome && (
        <p role="status" className="text-sm text-fg">
          {outcome.sent
            ? `A test mail was sent to ${user?.email ?? "your address"}.`
            : `The mail server did not take the test mail: ${outcome.error}`}
        </p>
      )}
      <Button type="button" variant="secondary" disabled={send.pending} onClick={() => void send.run()}>
        Send test mail
      </Button>
    </section>
  );
}
