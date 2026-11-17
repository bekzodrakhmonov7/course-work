"use client";

import { Suspense, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { SignedOutCard as Card } from "@/components/signed-out-card";
import { isApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { PasswordToggle } from "@/components/ui/password-toggle";
import { PasswordRequirements } from "@/components/ui/password-requirements";
import { PASSWORD_REFUSALS, refusedRequirement } from "@/lib/password-rule";

/** The API's refusal of one particular password. */
interface Refusal {
  password: string;
  requirement: string;
}

/**
 * Where an invitation link leads: <public address>/accept-invitation?token=<token>.
 * The page is outside the session gate. It works signed out, and it works
 * while someone else is signed in: it never redirects on an existing session,
 * and accepting replaces that session.
 */
export default function AcceptInvitationPage() {
  return (
    // useSearchParams needs a Suspense boundary.
    <Suspense fallback={null}>
      <AcceptInvitation />
    </Suspense>
  );
}

function AcceptInvitation() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const { acceptInvitation } = useAuth();
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  // One state for every reason a link cannot be used; the page never learns which it was.
  const [notValid, setNotValid] = useState(!token);
  const [refusal, setRefusal] = useState<Refusal | null>(null);

  // Validation failures and API rejections both surface through the banner.
  const submit = useAsyncAction(
    async () => {
      const name = fullName.trim();
      if (!name) throw new Error("Your name is required");
      // The invited address is not known here: the server judges that requirement.
      const failed = refusedRequirement(password, { name });
      if (failed) throw new Error(PASSWORD_REFUSALS[failed]);
      try {
        await acceptInvitation({ token, full_name: name, password });
      } catch (err) {
        if (isApiError(err, "gone")) {
          setNotValid(true);
          return;
        }
        if (isApiError(err) && err.code === "password_refused" && err.requirement) {
          setRefusal({ password, requirement: err.requirement });
        }
        throw err;
      }
      router.replace("/dashboard");
    },
    { fallback: "The invitation could not be accepted" }
  );

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submit.run();
  }

  if (notValid) {
    return (
      <Card title="Invitation no longer valid">
        <p role="alert" className="w-full text-center text-sm text-[#0F172A]">
          This invitation is no longer valid. Ask a system administrator for a new one.
        </p>
      </Card>
    );
  }

  return (
    <Card title="Accept your invitation" subtitle="Choose your name and a password">
      <form onSubmit={handleSubmit} noValidate className="w-full space-y-4">
        <ErrorBanner message={submit.error} />

        <Input
          id="full-name"
          label="Full name"
          type="text"
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          autoComplete="name"
          maxLength={200}
          autoFocus
        />

        <Input
          id="password"
          label="Password"
          type={showPassword ? "text" : "password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="new-password"
          trailing={<PasswordToggle shown={showPassword} onToggle={() => setShowPassword(!showPassword)} />}
        />

        <PasswordRequirements
          password={password}
          name={fullName}
          refused={refusal?.password === password ? refusal.requirement : null}
        />

        <Button
          type="submit"
          size="lg"
          className="w-full bg-[#2563EB] hover:bg-[#1D4ED8] text-white shadow-sm active:scale-[0.98]"
          disabled={submit.pending}
        >
          {submit.pending ? (
            <span className="flex items-center gap-2">
              <Spinner className="h-4 w-4 border-white" />
              Accepting...
            </span>
          ) : (
            "Accept invitation"
          )}
        </Button>
      </form>
    </Card>
  );
}
