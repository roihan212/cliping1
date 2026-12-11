"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { createProject, QuotaInfo } from "@/lib/api";

type AspectRatio = "9:16" | "4:5" | "1:1" | "16:9";
type FramingMode = "active_speaker_cut" | "center_crop" | "split_screen";

export default function UrlInputForm({ quota }: { quota?: QuotaInfo | null }) {
  const router = useRouter();
  const [url, setUrl] = useState("");
  const [language, setLanguage] = useState("id");
  const [maxClips, setMaxClips] = useState(5);
  const [maxDuration, setMaxDuration] = useState(60);
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("9:16");
  const [framingMode, setFramingMode] = useState<FramingMode>("active_speaker_cut");
  const [burnedInCaptions, setBurnedInCaptions] = useState(true);
  const [fastMode, setFastMode] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setError(null);
    setLoading(true);
    try {
      const proj = await createProject({
        youtubeUrl: url.trim(),
        languageHint: language,
        maxClips,
        maxDuration,
        aspectRatio,
        framingMode,
        burnedInCaptions,
        fastMode,
      });
      router.push(`/project/${proj.project_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Terjadi kesalahan");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_320px]">
      {/* Left Configuration Column */}
      <div className="space-y-5">
        {/* Video Source Card */}
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">Video</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            YouTube Watch, Shorts, atau youtu.be link. Mendukung Bahasa Indonesia & alih kode EN.
          </p>

          <div className="mt-4 inline-flex rounded-lg border border-slate-200 bg-slate-100 p-1 text-xs font-medium">
            <button
              type="button"
              onClick={() => setFastMode(true)}
              className={`rounded-md px-3 py-1.5 transition ${
                fastMode ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
              }`}
            >
              ⚡ Fast Mode (Instan)
            </button>
            <button
              type="button"
              onClick={() => setFastMode(false)}
              className={`rounded-md px-3 py-1.5 transition ${
                !fastMode ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
              }`}
            >
              🎯 High Precision (ASR Penuh)
            </button>
          </div>

          <div className="mt-4 space-y-1.5">
            <label className="block text-xs font-medium text-slate-700">Video link</label>
            <input
              type="url"
              required
              placeholder="https://www.youtube.com/watch?v=..."
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
            />
            <p className="text-[11px] text-slate-400">
              {fastMode
                ? "Fast Mode membaca transkrip langsung & hanya mengunduh segmen klip terpilih (hemat waktu 90%+)."
                : "High Precision mengunduh audio penuh & menjalankan WhisperX forced alignment."}
            </p>
          </div>
        </div>

        {/* Clips Configuration Card */}
        <div className="space-y-6 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">Clips</h2>
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700"
            >
              <option value="id">Indonesia + EN</option>
              <option value="en">English</option>
            </select>
          </div>

          {/* Sliders Row */}
          <div className="grid gap-6 sm:grid-cols-2">
            <div>
              <div className="mb-2 flex justify-between text-xs">
                <span className="font-medium text-slate-700">How many</span>
                <span className="font-semibold text-slate-900">Up to {maxClips}</span>
              </div>
              <input
                type="range"
                min={1}
                max={10}
                value={maxClips}
                onChange={(e) => setMaxClips(Number(e.target.value))}
                className="w-full accent-slate-900"
              />
              <div className="mt-1 flex justify-between text-[10px] text-slate-400">
                <span>1</span>
                <span>10</span>
              </div>
            </div>

            <div>
              <div className="mb-2 flex justify-between text-xs">
                <span className="font-medium text-slate-700">Clip length</span>
                <span className="font-semibold text-slate-900">20 to {maxDuration}s</span>
              </div>
              <input
                type="range"
                min={20}
                max={90}
                step={5}
                value={maxDuration}
                onChange={(e) => setMaxDuration(Number(e.target.value))}
                className="w-full accent-slate-900"
              />
              <div className="mt-1 flex justify-between text-[10px] text-slate-400">
                <span>20s</span>
                <span>90s</span>
              </div>
            </div>
          </div>

          {/* Aspect Ratio */}
          <div>
            <div className="mb-2.5 text-xs font-medium text-slate-700">Aspect ratio</div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {(
                [
                  { id: "9:16", label: "9:16", sub: "Shorts, Reels, TikTok" },
                  { id: "4:5", label: "4:5", sub: "Feed posts" },
                  { id: "1:1", label: "1:1", sub: "Square" },
                  { id: "16:9", label: "16:9", sub: "Widescreen" },
                ] as const
              ).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setAspectRatio(item.id)}
                  className={`rounded-xl border p-3 text-left transition ${
                    aspectRatio === item.id
                      ? "border-2 border-slate-900 bg-slate-50"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <div className="mb-2 flex h-12 items-center justify-center rounded-md bg-slate-900/90 text-[10px] font-bold text-white">
                    {item.label}
                  </div>
                  <div className="text-xs font-semibold text-slate-900">{item.label}</div>
                  <div className="text-[10px] text-slate-500">{item.sub}</div>
                </button>
              ))}
            </div>
          </div>

          {/* Framing */}
          <div>
            <div className="mb-2.5 text-xs font-medium text-slate-700">Framing</div>
            <div className="grid gap-3 sm:grid-cols-3">
              {(
                [
                  { id: "active_speaker_cut", title: "Follow the speaker", sub: "Keeps whoever talks in frame" },
                  { id: "center_crop", title: "Center crop", sub: "For one speaker who stays put" },
                  { id: "split_screen", title: "Split screen", sub: "For podcasts & dual speakers" },
                ] as const
              ).map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setFramingMode(f.id)}
                  className={`rounded-xl border p-3 text-left transition ${
                    framingMode === f.id
                      ? "border-2 border-slate-900 bg-slate-50"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
                    <span>{framingMode === f.id ? "◉" : "○"}</span>
                    <span>{f.title}</span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">{f.sub}</p>
                </button>
              ))}
            </div>
          </div>

          {/* Burned-in captions toggle */}
          <div className="flex items-center justify-between border-t border-slate-100 pt-4">
            <div>
              <div className="text-xs font-semibold text-slate-900">Burned-in captions</div>
              <div className="text-[11px] text-slate-500">Word by word, Hormozi pop-up style</div>
            </div>
            <button
              type="button"
              onClick={() => setBurnedInCaptions(!burnedInCaptions)}
              className={`relative h-6 w-11 rounded-full transition ${
                burnedInCaptions ? "bg-slate-900" : "bg-slate-300"
              }`}
            >
              <span
                className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition ${
                  burnedInCaptions ? "left-5" : "left-0.5"
                }`}
              />
            </button>
          </div>
        </div>
      </div>

      {/* Right Sticky Preview & Make Clips Card */}
      <div className="space-y-4">
        <div className="sticky top-6 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          {/* Sample Clip Preview */}
          <div className="rounded-xl bg-gradient-to-b from-slate-900 to-slate-950 p-4 text-white">
            <div className="mb-3 flex items-center justify-between text-[10px] font-semibold tracking-wider text-slate-300">
              <span>SAMPLE CLIP</span>
              <span>{aspectRatio}</span>
            </div>
            <div className="mx-auto flex h-64 w-36 flex-col items-center justify-between rounded-lg border border-slate-700 bg-slate-800/80 p-3 text-center">
              <span className="self-end rounded bg-black/60 px-1.5 py-0.5 text-[10px]">0:{maxDuration}</span>
              <div className="space-y-1">
                {burnedInCaptions && (
                  <>
                    <div className="rounded bg-white px-2 py-0.5 text-[10px] font-extrabold text-slate-900">
                      Jangan pernah bangun
                    </div>
                    <div className="text-xs font-black uppercase tracking-wide text-amber-400">
                      PRODUK DULU
                    </div>
                  </>
                )}
              </div>
              <span className="text-[9px] text-slate-400">{framingMode}</span>
            </div>
          </div>

          {/* Summary Table */}
          <div className="mt-4 space-y-2 border-b border-slate-100 pb-4 text-xs">
            <div className="flex justify-between">
              <span className="text-slate-500">Clips</span>
              <span className="font-medium text-slate-900">Up to {maxClips}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Length</span>
              <span className="font-medium text-slate-900">20–{maxDuration}s</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Speed</span>
              <span className="font-medium text-emerald-600">{fastMode ? "Fast Mode" : "Precision"}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Quota left</span>
              <span className="font-medium text-slate-900">
                {quota ? `${quota.remaining_minutes} min` : "120 min"}
              </span>
            </div>
          </div>

          {error && <p className="mt-3 text-xs text-rose-600">{error}</p>}

          <button
            type="submit"
            disabled={loading}
            className="mt-4 flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 py-2.5 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:opacity-50"
          >
            <span>✨</span>
            <span>{loading ? "Memproses..." : "Make clips"}</span>
          </button>
          <p className="mt-2 text-center text-[11px] text-slate-400">Failed videos don&apos;t use quota.</p>
        </div>
      </div>
    </form>
  );
}
