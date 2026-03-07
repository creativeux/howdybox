import type { CallRecord } from "../hooks/useCallLog";
import { callerDisplay, dispositionConfig, relativeTime } from "../utils/calls";
import { formatPhoneNumber } from "../utils/phone";

export function CallRow({
  call,
  animationDelay,
}: {
  call: CallRecord;
  animationDelay?: string;
}) {
  const dispo = dispositionConfig[call.disposition] ?? dispositionConfig.failed;
  const name = callerDisplay(call);

  return (
    <div
      className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-[#f0ece4]"
      style={
        animationDelay != null
          ? {
              animationName: "fadeSlideIn",
              animationDuration: "0.35s",
              animationTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)",
              animationFillMode: "backwards",
              animationDelay,
            }
          : undefined
      }
    >
      {/* Direction indicator with duration chip */}
      <div className="relative shrink-0">
        <div
          className={`flex h-9 w-9 items-center justify-center rounded-full text-sm font-medium ${
            call.direction === "incoming"
              ? "bg-[#2d7a4f]/10 text-[#2d7a4f]"
              : "bg-[#c27d0e]/10 text-[#c27d0e]"
          }`}
        >
          {call.direction === "incoming" ? "\u2199" : "\u2197"}
        </div>
        <span className="absolute -bottom-1 -right-1.5 rounded-full bg-[#2c2316] px-1 py-px font-mono text-[0.55rem] font-medium leading-tight text-white shadow-sm">
          {call.duration_seconds > 0 ? call.duration_display : "\u2014"}
        </span>
      </div>

      {/* Caller info */}
      <div className="min-w-0 flex-1">
        {name && (
          <p className="truncate text-sm font-medium text-[#2c2316]">{name}</p>
        )}
        <p className="font-mono text-[0.7rem] tabular-nums tracking-tight text-[#8c7e6e]">
          {formatPhoneNumber(call.phone_number)}
        </p>
      </div>

      {/* Disposition + timestamp */}
      <div className="shrink-0 text-right">
        <span
          className={`inline-flex items-center gap-1 rounded-full px-1.5 py-px text-[0.65rem] font-medium ${dispo.bg} ${dispo.text}`}
        >
          <span className={`inline-block h-1 w-1 rounded-full ${dispo.dot}`} />
          {dispo.label}
        </span>
        <p className="mt-0.5 text-[0.65rem] text-[#b0a494]" title={call.date}>
          {relativeTime(call.date)}
        </p>
      </div>
    </div>
  );
}
