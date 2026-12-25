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
      {/* the frame is dark (Figma); pages not yet redesigned keep their light background inside it */}
      <body className="min-h-screen bg-slate-100 font-sans antialiased">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
