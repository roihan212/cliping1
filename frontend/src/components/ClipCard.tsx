"use client";

import React, { useState } from "react";
import Link from "next/link";
import { API_BASE, ClipDraft, getDownloadMetadata, triggerFinalRender } from "@/lib/api";

export default function ClipCard({ clip, onUpdated }: { clip: ClipDraft; onUpdated?: () => void }) {
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);

  async function handleDownload() {
    setBusy(true);
    try {
      const meta = await getDownloadMetadata(clip.clip_id);
      const href = meta.download_url.startsWith("/") ? `${API_BASE}${meta.download_url}` : meta.download_url;
      const a = document.createElement("a");
      a.href = href;
      a.download = meta.filename;
      a.click();
    } finally {
      setBusy(false);
    }
  }

  async function handleRender() {
    setBusy(true);
    try {
      await triggerFinalRender(clip.clip_id);
      onUpdated?.();
    } finally {
      setBusy(false);
    }
  }

  function handleCopyCaption() {
    const text = `${clip.edl.social_caption}\n${clip.edl.hashtags.join(" ")}`;
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  const videoSrc = clip.final_video_url || clip.draft_video_url;
  const resolvedVideoUrl = videoSrc
    ? videoSrc.startsWith("/")
      ? `${API_BASE}${videoSrc}`
      : videoSrc
    : null;

  return (
    <div className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="space-y-2.5">
        {resolvedVideoUrl ? (
          <div className="overflow-hidden rounded-lg bg-slate-950">
            <video
              src={resolvedVideoUrl}
              controls
              playsInline
              preload="metadata"
              className="mx-auto aspect-[9/16] max-h-80 w-full object-contain"
            />
          </div>
        ) : (
          <div className="flex aspect-[9/16] max-h-48 w-full flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-slate-50 px-4 text-center text-xs text-slate-500">
            <span>🎬 Video belum dirender</span>
            <span className="mt-1 text-[11px] text-slate-400">Klik &ldquo;Render Final HD&rdquo; di bawah</span>
          </div>
        )}
        <div className="flex items-center justify-between">
          <span className="rounded-md bg-slate-900 px-2.5 py-0.5 text-xs font-semibold text-white">
            Kandidat #{clip.clip_index} • Skor {clip.edl.viral_score}
          </span>
          <span className="text-xs font-medium text-slate-500">
            {clip.edl.start_time.toFixed(1)}s – {clip.edl.end_time.toFixed(1)}s
          </span>
        </div>
        <h3 className="text-base font-bold text-slate-900">{clip.edl.suggested_title}</h3>
        <p className="text-xs text-slate-500">{clip.edl.viral_reason}</p>
        <p className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs italic text-slate-700">
          &ldquo;{clip.edl.hook_sentence}&rdquo;
        </p>
        <div className="flex flex-wrap gap-2 text-[11px] text-slate-500">
          <span>3s Score: {clip.edl.opening_3s_score}</span>
          <span>• {clip.edl.alignment_source}</span>
          <span>• {clip.edl.proofread_status}</span>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <Link
          href={`/project/${clip.project_id}/edit/${clip.clip_id}`}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          Edit Light (HITL)
        </Link>
        <button
          onClick={handleCopyCaption}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          {copied ? "Tersalin!" : "Copy Caption"}
        </button>
        {clip.status === "completed" ? (
          <button
            onClick={handleDownload}
            disabled={busy}
            className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
          >
            Download HD (.mp4)
          </button>
        ) : (
          <button
            onClick={handleRender}
            disabled={busy}
            className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
          >
            {clip.status === "rendering" ? "Merender..." : "Render Final HD"}
          </button>
        )}
      </div>
    </div>
  );
}
