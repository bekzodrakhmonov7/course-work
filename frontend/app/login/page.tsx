"use client";

import { useState, useEffect, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PasswordToggle } from "@/components/ui/password-toggle";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";

export default function LoginPage() {
  const router = useRouter();
  const { signIn, user } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    if (user) router.push("/dashboard");
  }, [user, router]);

  // Validation failures and API rejections both surface through the banner.
  const submit = useAsyncAction(
    async () => {
      if (!email.trim()) throw new Error("Email is required");
      if (!password) throw new Error("Password is required");
      await signIn(email, password);
      router.push("/dashboard");
    },
    { fallback: "Login failed" }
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
            Sign in to Course Work
          </h1>
          <p className="text-sm text-[#6B7280]">
            Continue your knowledge journey
          </p>
        </header>

        {/* Form */}
        <form onSubmit={handleSubmit} noValidate className="w-full space-y-4">
          <ErrorBanner message={submit.error} />

          <Input
            id="email"
            label="Email"
            type="email"
            placeholder="you@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
            autoFocus
          />

          <Input
            id="password"
            label="Password"
            type={showPassword ? "text" : "password"}
            placeholder="Enter your password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            trailing={
              <PasswordToggle shown={showPassword} onToggle={() => setShowPassword(!showPassword)} />
            }
          />

          <div className="text-right">
            <Link href="/forgot-password" className="text-sm text-[#2563EB] hover:underline">
              Forgot password?
            </Link>
          </div>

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
                Signing in...
              </span>
            ) : (
              "Sign in"
            )}
          </Button>
        </form>

        {/* Footer */}
        <footer className="mt-6 text-center">
          <p className="text-sm text-[#6B7280]">
            Don&apos;t have an account?{" "}
            <Link
              href="/register"
              className="text-[#2563EB] font-bold hover:underline"
            >
              Register
            </Link>
          </p>
        </footer>
      </main>
    </div>
  );
}
