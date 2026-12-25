import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Rocetri",
  description: "Computer-Aided Process Planning",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-slate-100 font-sans antialiased">
        <header className="border-b bg-white">
          <nav className="mx-auto flex max-w-7xl items-center gap-6 px-6 py-3 text-sm">
            <Link href="/upload" className="font-bold text-slate-900">Rocetri</Link>
            <Link href="/upload" className="text-slate-600 hover:text-slate-900">Upload</Link>
            <Link href="/verified" className="text-slate-600 hover:text-slate-900">Verified drawings</Link>
            <Link href="/part-models" className="text-slate-600 hover:text-slate-900">Part models</Link>
            <Link href="/process-plans" className="text-slate-600 hover:text-slate-900">Process plans</Link>
            <Link href="/shop" className="text-slate-600 hover:text-slate-900">Shop setup</Link>
            <Link href="/" className="text-slate-600 hover:text-slate-900">System status</Link>
          </nav>
        </header>
        {children}
      </body>
    </html>
  );
}
