"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { deleteProject, fetchProjects, ProjectStatus } from "@/lib/api";

export default function VideosHistoryPage() {
  const [projects, setProjects] = useState<ProjectStatus[]>([]);
  const [loading, setLoading] = useState(true);

  async function load() {
    try {
      const list = await fetchProjects();
      setProjects(list);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleDelete(id: string) {
    await deleteProject(id);
    setProjects((prev) => prev.filter((p) => p.project_id !== id));
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Videos & Riwayat Proyek</h1>
          <p className="mt-1 text-sm text-slate-500">Buka kembali galeri klip dari video yang pernah diproses.</p>
        </div>
        <Link
          href="/"
          className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
        >
          + New clips
        </Link>
      </div>

      {loading ? (
        <p className="text-sm text-slate-500">Memuat daftar proyek...</p>
      ) : projects.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
          Belum ada proyek video. Mulai dari menu <strong>New clips</strong>.
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {projects.map((p) => (
            <div key={p.project_id} className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">
                    {p.video_id}
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                      p.status === "completed" || p.status === "draft_ready"
                        ? "bg-emerald-50 text-emerald-700"
                        : p.status === "failed"
                        ? "bg-rose-50 text-rose-700"
                        : "bg-amber-50 text-amber-700"
                    }`}
                  >
                    {p.status} ({p.progress}%)
                  </span>
                </div>
                <p className="text-xs text-slate-600">{p.current_stage}</p>
              </div>
              <div className="mt-4 flex items-center justify-between gap-2">
                <Link
                  href={`/project/${p.project_id}`}
                  className="flex-1 rounded-lg bg-slate-900 py-1.5 text-center text-xs font-semibold text-white hover:bg-slate-800"
                >
                  Buka Galeri Klip
                </Link>
                <button
                  onClick={() => handleDelete(p.project_id)}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-rose-600 hover:bg-rose-50"
                >
                  Hapus
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

