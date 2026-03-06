import { useCallback, useEffect, useRef, useState } from "react";
import type { SnapshotProgress, SnapshotReport } from "../types/snapshot";

const BASE_URL = import.meta.env.VITE_API_URL ?? "";

interface UseSnapshotReturn {
  start: (account?: string) => void;
  reset: () => void;
  progress: SnapshotProgress | null;
  report: SnapshotReport | null;
  error: string | null;
  isCapturing: boolean;
}

export function useSnapshot(): UseSnapshotReturn {
  const [progress, setProgress] = useState<SnapshotProgress | null>(null);
  const [report, setReport] = useState<SnapshotReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isCapturing, setIsCapturing] = useState(false);
  const sourceRef = useRef<EventSource | null>(null);

  const start = useCallback((account?: string) => {
    // Clean up any existing connection
    sourceRef.current?.close();

    setProgress(null);
    setReport(null);
    setError(null);
    setIsCapturing(true);

    const params = account ? `?account=${encodeURIComponent(account)}` : "";
    const es = new EventSource(`${BASE_URL}/api/diagnostics/snapshot${params}`);
    sourceRef.current = es;

    es.addEventListener("progress", (e: MessageEvent) => {
      try {
        setProgress(JSON.parse(e.data) as SnapshotProgress);
      } catch {
        setError("Received malformed progress data");
        setIsCapturing(false);
        es.close();
      }
    });

    es.addEventListener("complete", (e: MessageEvent) => {
      try {
        setReport(JSON.parse(e.data) as SnapshotReport);
        setIsCapturing(false);
        es.close();
      } catch {
        setError("Received malformed report data");
        setIsCapturing(false);
        es.close();
      }
    });

    es.addEventListener("error", (e: MessageEvent) => {
      if (e.data) {
        try {
          const parsed = JSON.parse(e.data) as { detail?: string };
          setError(parsed.detail ?? "Diagnostic capture failed");
        } catch {
          setError("Diagnostic capture failed");
        }
      } else {
        setError("Connection lost during diagnostic capture");
      }
      setIsCapturing(false);
      es.close();
    });

    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED) return;
      setError("Connection lost during diagnostic capture");
      setIsCapturing(false);
      es.close();
    };
  }, []);

  useEffect(() => {
    return () => {
      sourceRef.current?.close();
    };
  }, []);

  const reset = useCallback(() => {
    sourceRef.current?.close();
    setProgress(null);
    setReport(null);
    setError(null);
    setIsCapturing(false);
  }, []);

  return { start, reset, progress, report, error, isCapturing };
}
