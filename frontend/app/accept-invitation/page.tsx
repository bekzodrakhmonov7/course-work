"use client";

import { Suspense, useState, type FormEvent, type ReactNode } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Image from "next/image";
import { useAuth } from "@/components/auth-provider";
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

function Card({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="min-h-screen flex items-center justify-center bg-[#F1F5F9] p-4">
      <main className="w-full max-w-[480px] bg-white rounded-xl border border-[#E2E8F0] shadow-[0_4px_6px_-1px_rgba(0,0,0,0.1),0_2px_4px_-1px_rgba(0,0,0,0.06)] p-6 md:p-8 flex flex-col items-center">
        <header className="text-center mb-6">
          <div className="w-16 h-16 bg-[#2563EB] rounded-full flex items-center justify-center mb-4 mx-auto overflow-hidden">
            <Image
              src="/logo.svg"
              alt="Course Work"
              width={40}
              height={40}
              className="object-contain brightness-0 invert"
            />
          </div>
          <h1 className="text-2xl font-semibold text-[#0F172A] mb-1">{title}</h1>
          {subtitle && <p className="text-sm text-[#6B7280]">{subtitle}</p>}
        </header>
        {children}
      </main>
    </div>
  );
}
