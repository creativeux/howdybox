import { createContext } from "react";
import type { DIDOption } from "../types/parental-controls";

export interface PhoneContextValue {
  dids: DIDOption[];
  isLoading: boolean;
  selectedDid: string | undefined;
  setSelectedDid: (did: string) => void;
}

export const PhoneContext = createContext<PhoneContextValue | null>(null);
