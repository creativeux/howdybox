import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, apiFetch } from "../api/client";
import type { SnapshotProgress, SnapshotReport } from "../types/snapshot";

const BASE_URL = import.meta.env.VITE_API_URL ?? "";

const CONNECTION_LOST = "Connection lost during diagnostic capture";

/**
 * Why the stream failed, when the server refused it outright.
 *
 * `EventSource` cannot read a non-200 response body, so a refused capture
 * (409 "Not available on this deployment", e.g. under shared provider
 * tenancy) looks like a dropped connection. The availability endpoint answers
 * the same question without starting a capture; resolves to its message for
 * a 409, otherwise `null` (keep the generic message).
 */
async function refusalReason(params: string): Promise<string | null> {
  try {
    await apiFetch<void>(`/api/diagnostics/snapshot/availability${params}`);
    return null;
  } catch (err) {
    if (err instanceof ApiError && err.status === 409) return err.message;
    return null;
  }
}

interface UseSnapshotReturn {
  start: (did?: string) => void;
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

  const start = useCallback((did?: string) => {
    // Clean up any existing connection
    sourceRef.current?.close();

    setProgress(null);
    setReport(null);
    setError(null);
    setIsCapturing(true);

    const params = did ? `?did=${encodeURIComponent(did)}` : "";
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
        setError(CONNECTION_LOST);
        // A refused capture (409) arrives here too: replace the generic
        // message with the server's, if this attempt is still current.
        void refusalReason(params).then((reason) => {
          if (reason !== null && sourceRef.current === es) setError(reason);
        });
      }
      setIsCapturing(false);
      es.close();
    });

    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED) return;
      setError(CONNECTION_LOST);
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
    sourceRef.current = null;
    setProgress(null);
    setReport(null);
    setError(null);
    setIsCapturing(false);
  }, []);

  return { start, reset, progress, report, error, isCapturing };
}
