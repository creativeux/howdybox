import { useContext } from "react";
import { PhoneContext } from "../contexts/PhoneContext";

export function useSelectedPhone() {
  const ctx = useContext(PhoneContext);
  if (!ctx) {
    throw new Error("useSelectedPhone must be used within a PhoneProvider");
  }
  return ctx;
}
