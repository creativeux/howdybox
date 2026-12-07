import type { ReactNode } from "react";
import type { CallRecord } from "../hooks/useCallLog";
import { callDuration, callOutcome, callerDisplay } from "../utils/calls";
import { formatPhoneNumber } from "../utils/phone";
import { Icon } from "./ui/Icon";
import type { IconName } from "./ui/icons";
import { IconDisc, ListRow } from "./ui/ListRow";

function callIcon(call: CallRecord): IconName {
  if (call.disposition === "missed" && call.direction === "incoming") {
    return "call-missed";
  }
  return call.direction === "incoming" ? "call-incoming" : "call-outgoing";
}

export interface CallRowProps {
  call: CallRecord;
  /** When the call happened, already worded: "4:12 PM" or "Yesterday". */
  when: string;
  /** Something to do about this call, shown under how it ended. */
  action?: ReactNode;
}

/** One call: who, which way, how it ended, when and for how long. */
export function CallRow({ call, when, action }: CallRowProps) {
  const name = callerDisplay(call);
  const missed = call.disposition === "missed" && call.direction === "incoming";
  return (
    <ListRow
      leading={
        <IconDisc tone={missed ? "missed" : undefined}>
          <Icon name={callIcon(call)} />
        </IconDisc>
      }
      title={
        name ?? (
          <span className="hb-mono">
            {formatPhoneNumber(call.phone_number)}
          </span>
        )
      }
      subtitle={
        action ? (
          <>
            {callOutcome(call)}
            <span style={{ display: "block" }}>{action}</span>
          </>
        ) : (
          callOutcome(call)
        )
      }
      trailing={
        <span style={{ textAlign: "right" }}>
          <span className="hb-mono" style={{ display: "block" }}>
            {when}
          </span>
          <span className="hb-sub hb-mono">
            {callDuration(call.duration_seconds)}
          </span>
        </span>
      }
    />
  );
}
