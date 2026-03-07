import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useDIDs } from "../hooks/useDIDs";
import { PhoneContext } from "./phone-context-value";

export type { PhoneContextValue } from "./phone-context-value";
export { PhoneContext } from "./phone-context-value";

const STORAGE_KEY = "howdybox:selectedDid";

function readStoredDid(): string | undefined {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? undefined;
  } catch {
    return undefined;
  }
}

function persistDid(did: string) {
  try {
    localStorage.setItem(STORAGE_KEY, did);
  } catch {
    // localStorage unavailable — selection still works in-memory
  }
}

export function PhoneProvider({ children }: { children: ReactNode }) {
  const { data: dids, isLoading } = useDIDs();
  const [rawSelectedDid, setRawSelectedDid] = useState<string | undefined>(
    readStoredDid,
  );

  // Derive validated selection: if stored DID isn't in the list, fall back to first
  const selectedDid = useMemo(() => {
    if (!dids || dids.length === 0) return rawSelectedDid;
    const valid = dids.some((d) => d.did === rawSelectedDid);
    return valid ? rawSelectedDid : dids[0].did;
  }, [dids, rawSelectedDid]);

  const setSelectedDid = useCallback((did: string) => {
    setRawSelectedDid(did);
    persistDid(did);
  }, []);

  // Persist auto-corrected selection to localStorage (when fallback kicks in).
  // Only writes to localStorage — does not call setState.
  useEffect(() => {
    if (selectedDid && selectedDid !== rawSelectedDid) {
      persistDid(selectedDid);
    }
  }, [selectedDid, rawSelectedDid]);

  const value = useMemo(
    () => ({
      dids: dids ?? [],
      isLoading,
      selectedDid,
      setSelectedDid,
    }),
    [dids, isLoading, selectedDid, setSelectedDid],
  );

  return (
    <PhoneContext.Provider value={value}>{children}</PhoneContext.Provider>
  );
}
