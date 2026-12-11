"use client";

import React, { useEffect, useState } from "react";
import UrlInputForm from "@/components/UrlInputForm";
import { fetchQuota, QuotaInfo } from "@/lib/api";

export default function HomePage() {
  const [quota, setQuota] = useState<QuotaInfo | null>(null);

  useEffect(() => {
    fetchQuota().then(setQuota).catch(() => setQuota(null));
  }, []);

  return (
    <div className="space-y-6">
      <section>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">New clips</h1>
        <p className="mt-1 text-sm text-slate-500">
          Send a long video and get its best moments back as ranked clips.
        </p>
      </section>

      <UrlInputForm quota={quota} />
    </div>
  );
}
