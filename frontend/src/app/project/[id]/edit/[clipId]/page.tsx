"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import TimelineEditor from "@/components/TimelineEditor";
import { ClipDraft, fetchProjectClips } from "@/lib/api";

export default function EditClipPage() {
  const params = useParams<{ id: string; clipId: string }>();
  const [clip, setClip] = useState<ClipDraft | null>(null);

  useEffect(() => {
    fetchProjectClips(params.id).then((list) => {
      const found = list.find((c) => c.clip_id === params.clipId) || null;
      setClip(found);
    });
  }, [params.id, params.clipId]);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold text-slate-900">Human-in-the-Loop Light Editor</h1>
        <Link href={`/project/${params.id}`} className="text-xs font-medium text-slate-700 hover:underline">
          ← Kembali ke Galeri Proyek
        </Link>
      </div>
      {clip ? <TimelineEditor initialClip={clip} /> : <p className="text-sm text-slate-500">Memuat editor...</p>}
    </div>
  );
}

