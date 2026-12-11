"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import ClipCard from "@/components/ClipCard";
import ProgressTracker from "@/components/ProgressTracker";
import { API_BASE, ClipDraft, fetchProjectClips, fetchProjectStatus, ProjectStatus } from "@/lib/api";

export default function ProjectPage() {
  const params = useParams<{ id: string }>();
  const projectId = params.id;
  const [status, setStatus] = useState<ProjectStatus | null>(null);
  const [clips, setClips] = useState<ClipDraft[]>([]);

  const loadData = useCallback(async () => {
    const st = await fetchProjectStatus(projectId);
    setStatus(st);
    if (st.status === "draft_ready" || st.status === "rendering" || st.status === "completed") {
      const list = await fetchProjectClips(projectId);
      setClips(list);
    }
  }, [projectId]);

  useEffect(() => {
    loadData();
    const timer = setInterval(loadData, 4000);
    return () => clearInterval(timer);
  }, [loadData]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Galeri Kandidat Klip Viral</h1>
          <p className="text-xs text-slate-500">Project ID: {projectId}</p>
        </div>
        {clips.length > 0 && (
          <a
            href={`${API_BASE}/api/v1/projects/${projectId}/download-all`}
            className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
          >
            Download Semua (.zip)
          </a>
        )}
      </div>

      {status && <ProgressTracker status={status} />}

      {clips.length > 0 && (
        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {clips.map((clip) => (
            <ClipCard key={clip.clip_id} clip={clip} onUpdated={loadData} />
          ))}
        </div>
      )}
    </div>
  );
}

