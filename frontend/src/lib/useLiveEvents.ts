"use client";

import { useEffect, useState } from "react";

export interface LiveIncidentEvent {
  id: number;
  code: string;
  title?: string;
  severity?: string;
  top_suspect_service?: string;
  status?: string;
  trigger_source?: string;
}

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "/api/v1";

export function useLiveEvents(onEvent?: (eventType: string, payload: Record<string, unknown>) => void) {
  const [connected, setConnected] = useState(false);
  const [latestIncident, setLatestIncident] = useState<LiveIncidentEvent | null>(null);

  useEffect(() => {
    if (typeof window === "undefined" || typeof EventSource === "undefined") return;

    const es = new EventSource(`${API_BASE}/events/stream`);

    const handleConnected = () => setConnected(true);
    const handleIncidentCreated = (e: MessageEvent) => {
      try {
        const data = JSON.parse(e.data) as LiveIncidentEvent;
        setLatestIncident(data);
        onEvent?.("incident_created", data as unknown as Record<string, unknown>);
      } catch {
        // ignore malformed event
      }
    };
    const handleIncidentUpdated = (e: MessageEvent) => {
      try {
        const data = JSON.parse(e.data) as Record<string, unknown>;
        onEvent?.("incident_updated", data);
      } catch {
        // ignore
      }
    };
    const handleModelTrained = (e: MessageEvent) => {
      try {
        const data = JSON.parse(e.data) as Record<string, unknown>;
        onEvent?.("model_trained", data);
      } catch {
        // ignore
      }
    };

    es.addEventListener("connected", handleConnected);
    es.addEventListener("incident_created", handleIncidentCreated);
    es.addEventListener("incident_updated", handleIncidentUpdated);
    es.addEventListener("model_trained", handleModelTrained);
    es.onerror = () => setConnected(false);

    return () => {
      es.close();
      setConnected(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return {
    connected,
    latestIncident,
    dismissLatest: () => setLatestIncident(null),
  };
}
