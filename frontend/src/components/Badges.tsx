"use client";

import React from "react";

export function SeverityBadge({ severity }: { severity: string }) {
  const s = (severity || "medium").toLowerCase();
  const styles: Record<string, string> = {
    critical: "bg-red-600/10 text-red-700 dark:text-red-400 border-red-600/30",
    high: "bg-amber-600/10 text-amber-700 dark:text-amber-400 border-amber-600/30",
    medium: "bg-blue-600/10 text-blue-700 dark:text-blue-400 border-blue-600/30",
    low: "bg-gray-500/10 text-gray-600 dark:text-gray-400 border-gray-500/30",
  };
  const labels: Record<string, string> = {
    critical: "KRİTİK",
    high: "YÜKSEK",
    medium: "ORTA",
    low: "DÜŞÜK",
  };
  return (
    <span className={`inline-flex items-center px-1.5 py-0.5 text-[10.5px] font-semibold font-mono-num border rounded-sm ${styles[s] || styles.medium}`}>
      {labels[s] || s.toUpperCase()}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const s = (status || "open").toLowerCase();
  const styles: Record<string, string> = {
    open: "bg-red-600/10 text-red-700 dark:text-red-400 border-red-600/30",
    investigating: "bg-amber-600/10 text-amber-700 dark:text-amber-400 border-amber-600/30",
    resolved: "bg-green-700/10 text-green-700 dark:text-green-400 border-green-700/30",
    healthy: "bg-green-700/10 text-green-700 dark:text-green-400 border-green-700/30",
    degraded: "bg-amber-600/10 text-amber-700 dark:text-amber-400 border-amber-600/30",
    critical: "bg-red-600/10 text-red-700 dark:text-red-400 border-red-600/30",
  };
  const labels: Record<string, string> = {
    open: "AÇIK",
    investigating: "İNCELENİYOR",
    resolved: "ÇÖZÜLDÜ",
    healthy: "SAĞLIKLI",
    degraded: "BOZULMUŞ",
    critical: "KRİTİK",
  };
  return (
    <span className={`inline-flex items-center px-1.5 py-0.5 text-[10.5px] font-semibold font-mono-num border rounded-sm ${styles[s] || styles.open}`}>
      {labels[s] || s.toUpperCase()}
    </span>
  );
}
