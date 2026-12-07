import { formatPhoneNumber } from "../../utils/phone";
import { CopyButton } from "./CopyButton";

export interface PhoneNumberProps {
  /** The number as stored (digits, any punctuation). */
  value: string;
  /** Show a copy button after the number. */
  copyable?: boolean;
}

/** A phone number set large in the monospace face. */
export function PhoneNumber({ value, copyable = false }: PhoneNumberProps) {
  const formatted = formatPhoneNumber(value);
  return (
    <div className="hb-number">
      <span className="hb-number-value">{formatted}</span>
      {copyable && (
        <span style={{ marginLeft: "auto" }}>
          <CopyButton value={formatted} label="Copy phone number" />
        </span>
      )}
    </div>
  );
}
