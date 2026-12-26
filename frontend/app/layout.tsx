import type { Metadata } from "next";

import AppShell from "@/components/shell/AppShell";

import "./globals.css";

export const metadata: Metadata = {
  title: "Rocetri",
  description: "Computer-Aided Process Planning",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      {/* every page is on the dark Figma design */}
      <body className="min-h-[var(--full-h)] bg-canvas font-sans text-ink antialiased">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
