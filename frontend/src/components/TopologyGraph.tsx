"use client";

import React, { useMemo } from "react";
import {
  Background,
  Controls,
  Edge,
  MarkerType,
  Node,
  ReactFlow,
  Position,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { TopologyEdgeItem, TopologyNodeItem } from "@/lib/types";
import { useTheme } from "@/lib/theme";

interface TopologyGraphProps {
  nodes: TopologyNodeItem[];
  edges: TopologyEdgeItem[];
  height?: number;
  highlightService?: string | null;
  onSelectService?: (serviceName: string) => void;
}

export function TopologyGraph({
  nodes,
  edges,
  height = 340,
  highlightService,
  onSelectService,
}: TopologyGraphProps) {
  const { theme } = useTheme();
  const isDark = theme === "dark";

  const { flowNodes, flowEdges } = useMemo(() => {
    // Compute topological depth (layered left-to-right layout)
    const incoming: Record<string, number> = {};
    const adj: Record<string, string[]> = {};
    nodes.forEach((n) => {
      incoming[n.name] = 0;
      adj[n.name] = [];
    });
    edges.forEach((e) => {
      if (adj[e.source]) adj[e.source].push(e.target);
      if (incoming[e.target] !== undefined) incoming[e.target] += 1;
    });

    const depth: Record<string, number> = {};
    const queue = nodes.filter((n) => (incoming[n.name] || 0) === 0).map((n) => n.name);
    if (queue.length === 0 && nodes.length > 0) queue.push(nodes[0].name);
    queue.forEach((q) => {
      depth[q] = 0;
    });

    let head = 0;
    while (head < queue.length) {
      const curr = queue[head++];
      const d = depth[curr] ?? 0;
      for (const nxt of adj[curr] || []) {
        if (depth[nxt] === undefined || depth[nxt] < d + 1) {
          depth[nxt] = Math.min(d + 1, 5);
          queue.push(nxt);
        }
      }
    }

    const byLayer: Record<number, TopologyNodeItem[]> = {};
    nodes.forEach((n) => {
      const layer = depth[n.name] ?? 0;
      if (!byLayer[layer]) byLayer[layer] = [];
      byLayer[layer].push(n);
    });

    const fNodes: Node[] = [];
    Object.entries(byLayer).forEach(([layerStr, items]) => {
      const layer = Number(layerStr);
      items.forEach((item, idx) => {
        const z = item.anomaly_score ?? item.last_anomaly_score ?? 0;
        const gatP = item.gat_probability ?? 0;
        const isTop = Boolean(item.is_top_suspect) || highlightService === item.name;
        const isCrit = isTop || item.health_status === "critical" || z >= 8 || (item.metric_missing_ratio ?? 0) >= 0.45;
        const isWarn = !isCrit && (item.health_status === "degraded" || item.is_anomalous || z >= 3.5);

        const borderColor = isCrit ? "#DC2626" : isWarn ? "#D97706" : isDark ? "#30363D" : "#CBD5E1";
        const bgColor = isTop
          ? isDark
            ? "#2A1215"
            : "#FEF2F2"
          : isWarn
          ? isDark
            ? "#261C0E"
            : "#FFFBEB"
          : isDark
          ? "#161B22"
          : "#FFFFFF";
        const badgeColor = isCrit ? "#DC2626" : isWarn ? "#D97706" : "#15803D";

        fNodes.push({
          id: item.name,
          position: { x: layer * 225 + 24, y: idx * 96 + 24 },
          sourcePosition: Position.Right,
          targetPosition: Position.Left,
          data: {
            label: (
              <div className="text-left leading-tight">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono-num font-semibold text-[11.5px] truncate">{item.name}</span>
                  <span
                    className="w-2 h-2 rounded-full shrink-0"
                    style={{ backgroundColor: badgeColor }}
                  />
                </div>
                <div className="mt-1 flex items-center justify-between gap-2 text-[10px] font-mono-num opacity-80">
                  <span>Z: {z.toFixed(1)}</span>
                  {gatP > 0 ? (
                    <span className="font-semibold" style={{ color: isTop ? "#DC2626" : undefined }}>
                      GAT: {(gatP * 100).toFixed(0)}%
                    </span>
                  ) : (
                    <span>{item.tier || "service"}</span>
                  )}
                </div>
                {(item.metric_missing_ratio ?? 0) >= 0.45 && (
                  <div className="mt-0.5 text-[9.5px] font-mono-num font-semibold text-red-600">
                    MISSING: {Math.round((item.metric_missing_ratio ?? 0) * 100)}%
                  </div>
                )}
              </div>
            ),
          },
          style: {
            width: 174,
            padding: "8px 10px",
            borderRadius: "4px",
            border: `${isTop ? 2 : 1}px solid ${borderColor}`,
            background: bgColor,
            color: isDark ? "#E6EDF3" : "#111827",
            boxShadow: isTop ? "0 0 0 2px rgba(220, 38, 38, 0.18)" : "none",
            cursor: onSelectService ? "pointer" : "default",
          },
        });
      });
    });

    const fEdges: Edge[] = edges.map((e, idx) => {
      const attn = e.attention_weight ?? 0;
      const errRate = e.error_rate ?? 0;
      const isHot = errRate >= 5 || (e.propagation_intensity ?? 0) >= 0.55;
      const stroke = isHot ? "#DC2626" : attn >= 0.3 ? "#D97706" : isDark ? "#4B5563" : "#94A3B8";
      const label =
        attn > 0
          ? `α=${attn.toFixed(2)}`
          : e.avg_latency_ms
          ? `${Math.round(e.avg_latency_ms)}ms`
          : undefined;

      return {
        id: `e-${e.source}-${e.target}-${idx}`,
        source: e.source,
        target: e.target,
        label,
        animated: isHot,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: stroke,
          width: 15,
          height: 15,
        },
        style: {
          stroke,
          strokeWidth: isHot ? 2.2 : 1.3,
        },
        labelStyle: {
          fontSize: 9.5,
          fontFamily: "'JetBrains Mono', monospace",
          fill: isDark ? "#9CA3AF" : "#475569",
        },
        labelBgStyle: {
          fill: isDark ? "#0E1116" : "#FFFFFF",
          fillOpacity: 0.9,
        },
      };
    });

    return { flowNodes: fNodes, flowEdges: fEdges };
  }, [nodes, edges, highlightService, isDark, onSelectService]);

  return (
    <div style={{ height }} className="w-full bg-canvas rounded-sm overflow-hidden">
      <ReactFlow
        nodes={flowNodes}
        edges={flowEdges}
        fitView
        fitViewOptions={{ padding: 0.18 }}
        proOptions={{ hideAttribution: true }}
        onNodeClick={(_, node) => onSelectService?.(node.id)}
      >
        <Background color={isDark ? "#262C36" : "#E2E8F0"} gap={18} size={1} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
