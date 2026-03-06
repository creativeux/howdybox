import type { CallRecord } from "../hooks/useCallLog";

export function relativeTime(dateStr: string): string {
  const now = Date.now();
  const then = new Date(dateStr).getTime();
  if (Number.isNaN(then)) return dateStr;
  const diffMs = now - then;
  const diffMin = Math.floor(diffMs / 60_000);
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  return `${diffDay}d ago`;
}

export const dispositionConfig: Record<
  string,
  { label: string; bg: string; text: string; dot: string }
> = {
  answered: {
    label: "Answered",
    bg: "bg-[#2d7a4f]/10",
    text: "text-[#2d7a4f]",
    dot: "bg-[#2d7a4f]",
  },
  missed: {
    label: "Missed",
    bg: "bg-[#b83d2e]/10",
    text: "text-[#b83d2e]",
    dot: "bg-[#b83d2e]",
  },
  busy: {
    label: "Busy",
    bg: "bg-[#c27d0e]/10",
    text: "text-[#c27d0e]",
    dot: "bg-[#c27d0e]",
  },
  failed: {
    label: "Failed",
    bg: "bg-[#f0ece4]",
    text: "text-[#8c7e6e]",
    dot: "bg-[#b0a494]",
  },
};

export function parseCallerName(callerId: string): string | null {
  const match = callerId.match(/^"([^"]+)"/);
  return match ? match[1] : null;
}

export function callerDisplay(call: CallRecord): string | null {
  if (call.direction !== "incoming") return null;
  const name = call.contact_name || parseCallerName(call.caller_id);
  if (!name) return null;
  return name;
}
