import type { Metadata } from "next";
import { connection } from "next/server";
import { AuthProvider } from "@/components/auth-provider";
// The fonts are files of the wiki itself: no page asks another server for anything (SR-06). The icon font is the
// one with the fill axis, which the icons use.
import "@fontsource-variable/inter/wght.css";
import "@fontsource-variable/material-symbols-outlined/fill.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "Course Work - Knowledge Management Wiki",
  description: "A collaborative knowledge management platform",
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  // Every page is rendered for its own request, never ahead of time: only then do its scripts carry the nonce of
  // that response's content security policy (SR-06).
  await connection();

  return (
    <html lang="en">
      <body className="min-h-dvh bg-surface text-foreground antialiased">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
