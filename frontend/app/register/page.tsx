"use client";

import { useState, useEffect, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { PasswordToggle } from "@/components/ui/password-toggle";

export default function RegisterPage() {
  const router = useRouter();
  const { register, user } = useAuth();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);

  const passwordMatch =
    confirmPassword.length > 0 && password === confirmPassword;
  const passwordMismatch =
    confirmPassword.length > 0 && password !== confirmPassword;

  useEffect(() => {
    if (user) router.push("/dashboard");
  }, [user, router]);

  // Validation failures and API rejections both surface through the banner.
  const submit = useAsyncAction(
    async () => {
      if (!fullName.trim()) throw new Error("Full name is required");
      if (!email.trim()) throw new Error("Email is required");
      if (password.length < 12) throw new Error("Password must be at least 12 characters");
      if (password !== confirmPassword) throw new Error("Passwords do not match");
      await register({
        email,
        password,
        full_name: fullName.trim() || null,
      });
      router.push("/dashboard");
    },
    { fallback: "Registration failed" }
  );

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submit.run();
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#F1F5F9] p-4">
      <main className="w-full max-w-[480px] bg-white rounded-xl border border-[#E2E8F0] shadow-[0_4px_6px_-1px_rgba(0,0,0,0.1),0_2px_4px_-1px_rgba(0,0,0,0.06)] p-6 md:p-8 flex flex-col items-center">
        {/* Header */}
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
          <h1 className="text-2xl font-semibold text-[#0F172A] mb-1">
            Create your account
          </h1>
          <p className="text-sm text-[#6B7280]">
            Start building your knowledge base
          </p>
        </header>

        {/* Form */}
        <form onSubmit={handleSubmit} noValidate className="w-full space-y-4">
          <ErrorBanner message={submit.error} />

          <Input
            id="full-name"
            label="Full Name"
            type="text"
            placeholder="John Doe"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            autoComplete="name"
            autoFocus
          />

          <Input
            id="email"
            label="Email"
            type="email"
            placeholder="you@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
          />

          <Input
            id="password"
            label="Password"
            type={showPassword ? "text" : "password"}
            placeholder="Create a strong password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
            hint="At least 12 characters"
            trailing={
              <PasswordToggle shown={showPassword} onToggle={() => setShowPassword(!showPassword)} />
            }
          />

          <Input
            id="confirm-password"
            label="Confirm Password"
            type={showConfirmPassword ? "text" : "password"}
            placeholder="Re-enter your password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            autoComplete="new-password"
            error={passwordMismatch ? "Passwords do not match" : undefined}
            hint={passwordMatch ? "Passwords match" : undefined}
            trailing={
              <PasswordToggle
                shown={showConfirmPassword}
                onToggle={() => setShowConfirmPassword(!showConfirmPassword)}
              />
            }
          />

          {/* Submit */}
          <Button
            type="submit"
            size="lg"
            className="w-full bg-[#2563EB] hover:bg-[#1D4ED8] text-white shadow-sm active:scale-[0.98]"
            disabled={submit.pending}
          >
            {submit.pending ? (
              <span className="flex items-center gap-2">
                <Spinner className="h-4 w-4 border-white" />
                Creating account...
              </span>
            ) : (
              "Create account"
            )}
          </Button>
        </form>

        {/* Footer */}
        <footer className="mt-6 text-center">
          <p className="text-sm text-[#6B7280]">
            Already have an account?{" "}
            <Link
              href="/login"
              className="text-[#2563EB] font-bold hover:underline"
            >
              Sign in
            </Link>
          </p>
        </footer>
      </main>
    </div>
  );
}
