import type { Metadata } from "next";
import React from "react";
import Link from "next/link";
import SidebarNav from "@/components/SidebarNav";
import "./globals.css";

export const metadata: Metadata = {
  title: "AutoClipper AI — New Clips",
  description: "Ubah video panjang menjadi klip pendek viral 9:16 dengan cepat dan presisi.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="id">
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased">
        <div className="flex min-h-screen">
          {/* Dark Navy Sidebar (ClipSDK Style) */}
          <aside className="hidden w-60 shrink-0 flex-col justify-between bg-[#0E172A] px-3 py-5 text-slate-300 md:flex">
            <div className="space-y-6">
              {/* Brand */}
              <Link href="/" className="flex items-center gap-2.5 px-3">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-rose-600 text-xs font-bold text-white">
                  ▶
                </span>
                <span className="text-base font-bold tracking-tight text-white">AutoClipper</span>
              </Link>

              <div className="px-3 text-xs font-medium text-slate-400">Personal Workspace</div>

              {/* Nav */}
              <SidebarNav />
            </div>

            {/* Bottom Quota & Profile Card */}
            <div className="space-y-3 px-1">
              <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-3.5">
                <div className="text-[11px] font-medium text-slate-400">Pipeline Speed</div>
                <div className="mt-0.5 text-sm font-bold text-white">Fast Mode Active</div>
                <div className="mt-1 text-[11px] text-slate-400">Transcript-First + Segment Render</div>
                <Link
                  href="/"
                  className="mt-3 block w-full rounded-lg bg-rose-600 py-1.5 text-center text-xs font-semibold text-white hover:bg-rose-500"
                >
                  + Buat Klip Baru
                </Link>
              </div>
              <div className="flex items-center gap-2.5 px-2 py-1">
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-slate-700 text-xs font-bold text-white">
                  AC
                </span>
                <div className="truncate text-xs">
                  <div className="font-medium text-white">Creator Studio</div>
                  <div className="text-[11px] text-slate-400">Local Dev</div>
                </div>
              </div>
            </div>
          </aside>

          {/* Main Light Content Area */}
          <div className="flex-1 overflow-y-auto">
            <main className="mx-auto max-w-6xl px-6 py-8">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
