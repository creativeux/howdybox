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
    bg: "bg-emerald-50",
    text: "text-emerald-700",
    dot: "bg-emerald-500",
  },
  missed: {
    label: "Missed",
    bg: "bg-red-50",
    text: "text-red-700",
    dot: "bg-red-500",
  },
  busy: {
    label: "Busy",
    bg: "bg-amber-50",
    text: "text-amber-700",
    dot: "bg-amber-500",
  },
  failed: {
    label: "Failed",
    bg: "bg-gray-100",
    text: "text-gray-600",
    dot: "bg-gray-400",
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
