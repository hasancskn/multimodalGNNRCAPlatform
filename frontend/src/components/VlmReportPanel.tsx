"use client";

import React, { useState } from "react";
import { ArrowRight, CheckSquare, Download, Eye, Printer, X } from "lucide-react";
import { VlmReport } from "@/lib/types";

interface VlmReportPanelProps {
  incidentId?: number;
  incidentCode: string;
  visualChannel: string;
  visualImagePaths: string[];
  vlmReport: VlmReport;
}

export function VlmReportPanel({
  incidentId,
  incidentCode,
  visualChannel,
  visualImagePaths,
  vlmReport,
}: VlmReportPanelProps) {
  const [lightboxUrl, setLightboxUrl] = useState<string | null>(null);

  const channelLabel: Record<string, string> = {
    synthetic_renderer: "Yerleşik Sentetik Pano Üretici (1280×720)",
    grafana_snapshot: "Grafana Image Renderer Snapshot",
    manual_upload: "Manuel Ekran Görüntüsü",
    "manual+synthetic": "Manuel + Yerleşik Sentetik Pano",
    "grafana+manual": "Grafana + Manuel Ekran Görüntüsü",
  };

  const renderInlineCode = (text: string) => {
    const parts = text.split(/(`[^`]+`)/g);
    return parts.map((part, idx) =>
      part.startsWith("`") && part.endsWith("`") && part.length > 2 ? (
        <code key={idx} className="inline-code-pill">
          {part.slice(1, -1)}
        </code>
      ) : (
        <React.Fragment key={idx}>{part}</React.Fragment>
      )
    );
  };

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <h3 className="text-[13.5px] font-semibold text-ink">
            Aşama 2 — Çok Modlu VLM Teşhis Raporu ve Müdahale Adımları
          </h3>
          <div className="text-[11px] font-mono-num text-muted mt-0.5 flex flex-wrap items-center gap-2">
            <span>MOTOR: {vlmReport.engine_used}</span>
            <span>|</span>
            <span>GÖRSEL KANAL: {channelLabel[visualChannel] || visualChannel}</span>
            <span>|</span>
            <span>TOKEN TASARRUFU: %{vlmReport.estimated_token_savings_pct}</span>
            <span>|</span>
            <span>GECİKME: {vlmReport.inference_latency_ms} ms</span>
          </div>
        </div>
        <div className="flex items-center gap-2 no-print">
          {incidentId && (
            <a
              href={`/api/v1/incidents/${incidentId}/export/markdown`}
              className="btn-secondary !py-1 !px-2.5 text-[12px]"
              download={`${incidentCode}-rca-report.md`}
            >
              <Download className="w-3.5 h-3.5" />
              <span>Markdown</span>
            </a>
          )}
          <button
            type="button"
            onClick={() => window.print()}
            className="btn-secondary !py-1 !px-2.5 text-[12px]"
          >
            <Printer className="w-3.5 h-3.5" />
            <span>PDF / Yazdır</span>
          </button>
        </div>
      </div>

      <div className="p-4 grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Visual Dashboard Evidence Box */}
        <div className="lg:col-span-5 space-y-2.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">
            Analiz Edilen Gözlemlenebilirlik Pano Görselleri ({visualImagePaths.length})
          </div>
          {visualImagePaths.length === 0 ? (
            <div className="border border-dashed border-line rounded-sm p-6 text-center text-muted text-[12px]">
              Görsel pano kaydı bulunmuyor.
            </div>
          ) : (
            <div className="space-y-2">
              {visualImagePaths.map((imgUrl, idx) => (
                <div
                  key={`${imgUrl}-${idx}`}
                  className="border border-line rounded-sm overflow-hidden bg-canvas group relative"
                >
                  <img
                    src={imgUrl}
                    alt={`RCA Pano Görseli ${idx + 1}`}
                    className="w-full h-auto block cursor-zoom-in dark:brightness-[0.92] dark:contrast-[1.04]"
                    onClick={() => setLightboxUrl(imgUrl)}
                  />
                  <button
                    type="button"
                    onClick={() => setLightboxUrl(imgUrl)}
                    className="absolute bottom-2 right-2 btn-secondary !py-1 !px-2 text-[11px] no-print"
                  >
                    <Eye className="w-3 h-3" />
                    <span>Büyüt</span>
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Structured Multimodal Synthesis */}
        <div className="lg:col-span-7 space-y-4">
          {/* Root Cause Summary Banner */}
          <div className="border border-red-600/30 bg-red-600/5 rounded-sm p-3">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
              <div className="flex items-center gap-2">
                <span className="text-[11px] font-semibold uppercase text-muted">KÖK NEDEN SERVİSİ:</span>
                <span className="font-mono-num font-bold text-[13.5px] text-critical">
                  {vlmReport.root_cause_service}
                </span>
              </div>
              <div className="flex items-center gap-3 font-mono-num text-[11.5px]">
                <span className="px-2 py-0.5 bg-surface border border-line rounded-sm">
                  KATEGORİ: <strong>{vlmReport.fault_category}</strong>
                </span>
                <span className="px-2 py-0.5 bg-surface border border-line rounded-sm">
                  GÜVEN: <strong>%{(vlmReport.confidence * 100).toFixed(1)}</strong>
                </span>
              </div>
            </div>
            <p className="text-[12.5px] text-ink leading-relaxed m-0">{renderInlineCode(vlmReport.summary || "")}</p>
          </div>

          {/* Propagation Chain */}
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-1.5">
              Hata Yayılım Zinciri (Kök Neden → Etkilenen Üst Akış)
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {(vlmReport.propagation_chain || []).map((svc, idx) => (
                <React.Fragment key={`${svc}-${idx}`}>
                  <span
                    className={`font-mono-num text-[11.5px] px-2 py-1 rounded-sm border ${
                      idx === 0
                        ? "border-red-600/40 bg-red-600/10 text-critical font-semibold"
                        : "border-line bg-subtle text-ink"
                    }`}
                  >
                    {svc}
                  </span>
                  {idx < vlmReport.propagation_chain.length - 1 && (
                    <ArrowRight className="w-3.5 h-3.5 text-muted" />
                  )}
                </React.Fragment>
              ))}
            </div>
          </div>

          {/* Visual + Log Evidence side by side */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="border border-line rounded-sm p-3 bg-canvas/40">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-1.5">
                Görsel Pano Bulguları
              </div>
              <ul className="space-y-1.5 text-[12px] text-ink list-disc pl-4 m-0">
                {(vlmReport.visual_findings || []).map((vf, idx) => (
                  <li key={idx}>{vf}</li>
                ))}
              </ul>
            </div>

            <div className="border border-line rounded-sm p-3 bg-canvas/40">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-1.5">
                Drain3 Log Şablon Kanıtları
              </div>
              <ul className="space-y-1.5 text-[11.5px] font-mono-num text-ink list-none p-0 m-0">
                {(vlmReport.log_evidence || []).map((le, idx) => (
                  <li key={idx} className="border-l-2 border-primary pl-2 break-words">
                    {le}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* Runbook Remediation Steps */}
          <div className="border border-line rounded-sm p-3">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-2 flex items-center gap-1.5">
              <CheckSquare className="w-3.5 h-3.5 text-primary" />
              <span>Önerilen SRE Müdahale Adımları (Runbook)</span>
            </div>
            <ol className="space-y-1.5 text-[12.5px] text-ink list-none p-0 m-0">
              {(vlmReport.remediation_steps || []).map((step, idx) => (
                <li key={idx} className="p-2 bg-subtle/60 border border-line rounded-sm font-normal leading-relaxed break-words">
                  {renderInlineCode(step)}
                </li>
              ))}
            </ol>
          </div>
        </div>
      </div>

      {/* Lightbox Modal */}
      {lightboxUrl && (
        <div
          className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-6"
          onClick={() => setLightboxUrl(null)}
        >
          <div className="relative max-w-[1320px] w-full bg-surface border border-line rounded-sm p-2" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-2 py-1.5 border-b border-line mb-2">
              <span className="font-mono-num text-[12px] text-muted">{lightboxUrl}</span>
              <button type="button" onClick={() => setLightboxUrl(null)} className="btn-secondary !p-1">
                <X className="w-4 h-4" />
              </button>
            </div>
            <img src={lightboxUrl} alt="Pano Yakınlaştırma" className="w-full h-auto max-h-[82vh] object-contain" />
          </div>
        </div>
      )}
    </div>
  );
}
