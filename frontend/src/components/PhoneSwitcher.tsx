import { useSelectedPhone } from "../hooks/useSelectedPhone";
import { formatPhoneNumber } from "../utils/phone";

export function PhoneSwitcher() {
  const { dids, isLoading, selectedDid, setSelectedDid } = useSelectedPhone();

  if (isLoading) {
    return (
      <div className="h-8 w-40 animate-pulse rounded-lg bg-[#ece6da]/60" />
    );
  }

  if (dids.length === 0) return null;

  // Single DID — render as static text, no dropdown
  if (dids.length === 1) {
    const did = dids[0];
    return (
      <span className="rounded-lg border border-[#e0d8ca] bg-[#fdfcf9] px-3 py-1 font-mono text-sm font-medium text-[#2c2316] shadow-sm">
        {formatPhoneNumber(did.did)}
        {did.description && (
          <span className="ml-2 font-sans text-xs font-normal text-[#8c7e6e]">
            {did.description}
          </span>
        )}
      </span>
    );
  }

  return (
    <select
      value={selectedDid ?? ""}
      onChange={(e) => setSelectedDid(e.target.value)}
      className="rounded-lg border border-[#e0d8ca] bg-[#fdfcf9] px-3 py-1 font-mono text-sm font-medium text-[#2c2316] shadow-sm transition-colors hover:border-[#c9bfae] focus:border-[#c27d0e] focus:outline-none focus:ring-1 focus:ring-[#c27d0e]/30"
    >
      {dids.map((did) => (
        <option key={did.did} value={did.did}>
          {formatPhoneNumber(did.did)}
          {did.description ? ` — ${did.description}` : ""}
        </option>
      ))}
    </select>
  );
}
