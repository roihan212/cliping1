"use client";

import React, { useState } from "react";
import { ClipDraft, triggerFinalRender, updateClipDraft, WordTimestamp } from "@/lib/api";

export default function TimelineEditor({ initialClip }: { initialClip: ClipDraft }) {
  const [words, setWords] = useState<WordTimestamp[]>(initialClip.edl.proofread_words);
  const [startTime, setStartTime] = useState(initialClip.edl.start_time);
  const [endTime, setEndTime] = useState(initialClip.edl.end_time);
  const [brollCues, setBrollCues] = useState(initialClip.edl.broll_cues);
  const [framingMode, setFramingMode] = useState(initialClip.edl.framing_mode);
  const [title, setTitle] = useState(initialClip.edl.suggested_title);
  const [caption, setCaption] = useState(initialClip.edl.social_caption);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  function handleWordEdit(idx: number, newText: string) {
    const clean = newText.trim().split(/\s+/)[0] || words[idx].word;
    setWords((prev) => prev.map((w, i) => (i === idx ? { ...w, word: clean } : w)));
  }

  function toggleHighlight(idx: number) {
    setWords((prev) => prev.map((w, i) => (i === idx ? { ...w, highlight: !w.highlight } : w)));
  }

  function setTrimStartFromWord(w: WordTimestamp) {
    setStartTime(Math.max(0, Number((w.start - 0.25).toFixed(3))));
  }

  function setTrimEndFromWord(w: WordTimestamp) {
    setEndTime(Number((w.end + 0.35).toFixed(3)));
  }

  async function handleSave(triggerRender: boolean) {
    setSaving(true);
    setMessage(null);
    try {
      await updateClipDraft(initialClip.clip_id, {
        start_time: startTime,
        end_time: endTime,
        proofread_words: words,
        broll_cues: brollCues,
        framing_mode: framingMode,
        suggested_title: title,
        social_caption: caption,
      });
      if (triggerRender) {
        await triggerFinalRender(initialClip.clip_id);
        setMessage("Perubahan disimpan & Final HD Render (Stage 2) telah dipicu!");
      } else {
        setMessage("Draf EDL berhasil disimpan.");
      }
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Gagal menyimpan draf.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Judul Hook</label>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
          />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Mode Framing (AV-ASD)</label>
          <select
            value={framingMode}
            onChange={(e) => setFramingMode(e.target.value as typeof framingMode)}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
          >
            <option value="active_speaker_cut">Active Speaker Cut (Light-ASD)</option>
            <option value="split_screen">Split Screen (Multi-Pembicara)</option>
            <option value="center_crop">Center Crop</option>
          </select>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-4 text-xs text-slate-600">
        <span>Start: <strong className="text-slate-900">{startTime.toFixed(2)}s</strong></span>
        <span>End: <strong className="text-slate-900">{endTime.toFixed(2)}s</strong></span>
        <span>Durasi: <strong className="text-slate-900">{(endTime - startTime).toFixed(2)}s</strong></span>
      </div>

      <div>
        <p className="mb-2 text-xs font-medium text-slate-600">
          Transcript-Based Editor (Klik kata untuk ubah teks, ikon ★ untuk highlight Hormozi, atau [S / E] untuk word-trim):
        </p>
        <div className="flex flex-wrap gap-2 rounded-lg border border-slate-200 bg-slate-50 p-4">
          {words.map((w, i) => (
            <div key={w.idx} className="flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 shadow-xs">
              <input
                value={w.word}
                onChange={(e) => handleWordEdit(i, e.target.value)}
                className={`w-20 bg-transparent text-xs focus:outline-none ${
                  w.highlight ? "font-bold text-amber-600" : "text-slate-900"
                }`}
              />
              <button
                type="button"
                onClick={() => toggleHighlight(i)}
                title="Toggle Highlight"
                className="text-[11px] text-amber-500"
              >
                ★
              </button>
              <button
                type="button"
                onClick={() => setTrimStartFromWord(w)}
                title="Set Start"
                className="text-[10px] font-semibold text-emerald-600"
              >
                [S
              </button>
              <button
                type="button"
                onClick={() => setTrimEndFromWord(w)}
                title="Set End"
                className="text-[10px] font-semibold text-indigo-600"
              >
                E]
              </button>
            </div>
          ))}
        </div>
      </div>

      {brollCues.length > 0 && (
        <div>
          <p className="mb-2 text-xs font-medium text-slate-600">Toggle B-Roll Kontekstual:</p>
          <div className="space-y-2">
            {brollCues.map((cue, idx) => (
              <label key={idx} className="flex items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={cue.enabled}
                  onChange={() =>
                    setBrollCues((prev) => prev.map((c, j) => (j === idx ? { ...c, enabled: !c.enabled } : c)))
                  }
                />
                <span>
                  @{cue.timestamp_offset}s ({cue.duration}s) — Queries: {cue.queries.join(", ")}
                </span>
              </label>
            ))}
          </div>
        </div>
      )}

      <div>
        <label className="mb-1 block text-xs font-medium text-slate-600">Social Caption (CTA)</label>
        <textarea
          rows={2}
          value={caption}
          onChange={(e) => setCaption(e.target.value)}
          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
        />
      </div>

      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          disabled={saving}
          onClick={() => handleSave(false)}
          className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          Simpan Draf
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={() => handleSave(true)}
          className="rounded-lg bg-slate-900 px-5 py-2 text-sm font-semibold text-white hover:bg-slate-800"
        >
          Simpan & Render Final HD
        </button>
      </div>
      {message && <p className="text-sm font-medium text-emerald-600">{message}</p>}
    </div>
  );
}

