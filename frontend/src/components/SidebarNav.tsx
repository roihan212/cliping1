"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

export default function SidebarNav() {
  const pathname = usePathname();
  const isNew = pathname === "/";
  const isVideos = pathname.startsWith("/videos") || pathname.startsWith("/project");

  return (
    <nav className="space-y-1 text-sm">
      <Link
        href="/"
        className={`flex items-center gap-2.5 rounded-lg px-3 py-2 transition ${
          isNew ? "bg-slate-800 font-medium text-white" : "text-slate-300 hover:bg-slate-800/70 hover:text-white"
        }`}
      >
        <span>＋</span>
        <span>New clips</span>
      </Link>
      <Link
        href="/videos"
        className={`flex items-center gap-2.5 rounded-lg px-3 py-2 transition ${
          isVideos ? "bg-slate-800 font-medium text-white" : "text-slate-300 hover:bg-slate-800/70 hover:text-white"
        }`}
      >
        <span>🎬</span>
        <span>Videos</span>
      </Link>
      <a
        href="http://localhost:8000/docs"
        target="_blank"
        rel="noreferrer"
        className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-slate-300 hover:bg-slate-800/70 hover:text-white"
      >
        <span>⚡</span>
        <span>API Docs</span>
      </a>
    </nav>
  );
}

