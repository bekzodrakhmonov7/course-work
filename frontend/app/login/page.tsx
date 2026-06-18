"use client";

import { useState, useEffect, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { login, getMe } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";

export default function LoginPage() {
  const router = useRouter();
  const { setSession, user } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    if (user) router.push("/dashboard");
  }, [user, router]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");

    if (!email.trim()) {
      setError("Email is required");
      return;
    }
    if (!password) {
      setError("Password is required");
      return;
    }

    setIsLoading(true);
    try {
      const tokenRes = await login(email, password);
      const userData = await getMe(tokenRes.access_token);
      setSession(tokenRes.access_token, userData);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setIsLoading(false);
    }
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
        <form onSubmit={handleSubmit} className="w-full space-y-4">
          {error && (
            <div
              className="rounded-md bg-red-50 border border-red-200 p-3 text-sm text-destructive"
              role="alert"
            >
              {error}
            </div>
          )}

          {/* Email */}
          <div className="flex flex-col space-y-1.5">
            <label className="text-[#0F172A] font-semibold text-sm" htmlFor="email">
              Email
            </label>
            <input
              id="email"
              type="email"
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
              autoFocus
              className="w-full px-4 py-2 rounded-lg border border-[#D1D5DB] bg-white text-sm text-[#0F172A] placeholder:text-[#9CA3AF] transition-all duration-200 focus:outline-none focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/20"
            />
          </div>

          {/* Password */}
          <div className="flex flex-col space-y-1.5">
            <label className="text-[#0F172A] font-semibold text-sm" htmlFor="password">
              Password
            </label>
            <div className="relative">
              <input
                id="password"
                type={showPassword ? "text" : "password"}
                placeholder="Enter your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                className="w-full px-4 py-2 rounded-lg border border-[#D1D5DB] bg-white text-sm text-[#0F172A] placeholder:text-[#9CA3AF] transition-all duration-200 focus:outline-none focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/20"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-[#737686] hover:text-[#2563EB] transition-colors duration-200"
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                <Icon name={showPassword ? "visibility_off" : "visibility"} className="text-[20px]" />
              </button>
            </div>
          </div>

          {/* Submit */}
          <Button
            type="submit"
            size="lg"
            className="w-full bg-[#2563EB] hover:bg-[#1D4ED8] text-white shadow-sm active:scale-[0.98]"
            disabled={isLoading}
          >
            {isLoading ? (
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
