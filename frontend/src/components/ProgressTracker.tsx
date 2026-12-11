"use client";

import React from "react";
import { ProjectStatus } from "@/lib/api";

export default function ProgressTracker({ status }: { status: ProjectStatus }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-2 flex items-center justify-between text-sm">
        <span className="font-semibold text-slate-800">{status.current_stage}</span>
        <span className="font-bold text-slate-900">{status.progress}%</span>
      </div>
      <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
        <div
          className="h-full bg-slate-900 transition-all duration-300"
          style={{ width: `${status.progress}%` }}
        />
      </div>
      {status.cache_hit && (
        <p className="mt-2 text-xs font-medium text-emerald-600">
          Cache Hit: Memuat hasil analisis tersimpan secara instan.
        </p>
      )}
      {status.error_message && <p className="mt-2 text-xs text-rose-600">{status.error_message}</p>}
    </div>
  );
}
