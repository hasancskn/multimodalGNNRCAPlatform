"use client";

import React, { useEffect, useRef } from "react";
import * as echarts from "echarts";
import { MetricPoint } from "@/lib/types";
import { useTheme } from "@/lib/theme";

interface MetricsChartProps {
  metricsSeries: Record<string, MetricPoint[]>;
  focusService: string;
  neighborServices?: string[];
  faultStartIdx?: number;
  faultEndIdx?: number;
}

const METRIC_PANELS: Array<{
  key: keyof MetricPoint;
  title: string;
  unit: string;
}> = [
  { key: "p95_latency_ms", title: "p95 Gecikme (ms)", unit: "ms" },
  { key: "error_rate_5xx", title: "5xx Hata Oranı (%)", unit: "%" },
  { key: "cpu_cores", title: "CPU Kullanımı (cores)", unit: "cores" },
  { key: "anon_memory_mb", title: "cgroup v2 Anon Bellek (MB)", unit: "MB" },
];

function SingleMetricPanel({
  title,
  unit,
  field,
  services,
  metricsSeries,
  faultStartIdx,
  faultEndIdx,
  isDark,
  syncGroup,
}: {
  title: string;
  unit: string;
  field: keyof MetricPoint;
  services: string[];
  metricsSeries: Record<string, MetricPoint[]>;
  faultStartIdx: number;
  faultEndIdx: number;
  isDark: boolean;
  syncGroup: string;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = echarts.init(containerRef.current);
    chart.group = syncGroup;
    echarts.connect(syncGroup);

    const refSeries = metricsSeries[services[0]] || Object.values(metricsSeries)[0] || [];
    const xLabels = refSeries.map((p, idx) => p.timestamp || `W${idx}`);
    // High-contrast accessible series palettes for Light and Carbon Dark themes
    const colors = isDark
      ? ["#F87171", "#60A5FA", "#FBBF24", "#34D399"]
      : ["#DC2626", "#1D4ED8", "#D97706", "#475569"];

    const series: echarts.SeriesOption[] = services.map((svc, idx) => {
      const pts = metricsSeries[svc] || [];
      return {
        name: idx === 0 ? `${svc} (ODAK)` : svc,
        type: "line",
        showSymbol: idx === 0,
        symbolSize: 4,
        connectNulls: false,
        lineStyle: {
          width: idx === 0 ? 2.2 : 1.4,
          type: idx === 2 ? "dashed" : "solid",
          color: colors[idx % colors.length],
        },
        itemStyle: { color: colors[idx % colors.length] },
        data: pts.map((p) => {
          const val = p[field];
          return typeof val === "number" ? val : null;
        }),
        markArea:
          idx === 0 && xLabels.length > 0
            ? {
                silent: true,
                itemStyle: { color: isDark ? "rgba(220,38,38,0.16)" : "rgba(220,38,38,0.10)" },
                data: [
                  [
                    { xAxis: Math.max(0, Math.min(faultStartIdx, xLabels.length - 1)) },
                    { xAxis: Math.max(0, Math.min(faultEndIdx, xLabels.length - 1)) },
                  ],
                ],
              }
            : undefined,
      };
    });

    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        backgroundColor: isDark ? "#161B22" : "#FFFFFF",
        borderColor: isDark ? "#262C36" : "#DDE1E6",
        textStyle: {
          color: isDark ? "#E6EDF3" : "#111827",
          fontSize: 11,
          fontFamily: "'JetBrains Mono', monospace",
        },
      },
      legend: {
        top: 2,
        right: 8,
        textStyle: { color: isDark ? "#8B949E" : "#4B5563", fontSize: 10 },
        itemWidth: 14,
        itemHeight: 8,
      },
      grid: { left: 48, right: 14, top: 30, bottom: 26 },
      xAxis: {
        type: "category",
        data: xLabels,
        axisLine: { lineStyle: { color: isDark ? "#262C36" : "#CBD5E1" } },
        axisLabel: { color: isDark ? "#8B949E" : "#4B5563", fontSize: 10, fontFamily: "'JetBrains Mono', monospace" },
      },
      yAxis: {
        type: "value",
        name: unit,
        nameTextStyle: { color: isDark ? "#8B949E" : "#4B5563", fontSize: 10 },
        splitLine: { lineStyle: { color: isDark ? "#1F242D" : "#E5E7EB", type: "dashed" } },
        axisLabel: { color: isDark ? "#8B949E" : "#4B5563", fontSize: 10, fontFamily: "'JetBrains Mono', monospace" },
      },
      series,
    });

    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [title, unit, field, services, metricsSeries, faultStartIdx, faultEndIdx, isDark, syncGroup]);

  return (
    <div className="panel p-2.5">
      <div className="text-[11.5px] font-semibold text-ink mb-1">{title}</div>
      <div ref={containerRef} className="w-full h-[185px]" />
    </div>
  );
}

export function MetricsChartGrid({
  metricsSeries,
  focusService,
  neighborServices = [],
  faultStartIdx = 14,
  faultEndIdx = 23,
}: MetricsChartProps) {
  const { theme } = useTheme();
  const isDark = theme === "dark";

  const available = Object.keys(metricsSeries || {});
  if (available.length === 0) {
    return (
      <div className="panel p-6 text-center text-muted text-[12.5px]">
        Bu olay için zaman serisi metriği kaydedilmemiş.
      </div>
    );
  }

  const primary = metricsSeries[focusService] ? focusService : available[0];
  const others = [
    ...neighborServices.filter((s) => s !== primary && metricsSeries[s]),
    ...available.filter((s) => s !== primary && !neighborServices.includes(s)),
  ].slice(0, 3);
  const selectedServices = [primary, ...others];

  // Auto-switch panel 4 to db_pool_used if DB pool hit high utilization
  const primaryRows = metricsSeries[primary] || [];
  const maxDb = Math.max(...primaryRows.map((r) => r.db_pool_used ?? 0), 0);
  const panels = METRIC_PANELS.map((p) =>
    p.key === "anon_memory_mb" && maxDb >= 75
      ? { key: "db_pool_used" as keyof MetricPoint, title: "DB Bağlantı Havuzu Kullanımı (%)", unit: "%" }
      : p
  );

  const syncGroup = `nexus-metrics-sync-${primary}`;

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
      {panels.map((p) => (
        <SingleMetricPanel
          key={p.key}
          title={p.title}
          unit={p.unit}
          field={p.key}
          services={selectedServices}
          metricsSeries={metricsSeries}
          faultStartIdx={faultStartIdx}
          faultEndIdx={faultEndIdx}
          isDark={isDark}
          syncGroup={syncGroup}
        />
      ))}
    </div>
  );
}
