import { useEffect, useState } from "react";

export interface CopyButtonProps {
  /** The text placed on the clipboard. */
  value: string;
  /** Says what is copied, for assistive technology: "Copy phone number". */
  label?: string;
}

type CopyState = "idle" | "copied" | "failed";

const WORDS: Record<CopyState, string> = {
  idle: "Copy",
  copied: "Copied",
  failed: "Couldn't copy",
};

/** Copies a value and confirms in words. */
export function CopyButton({ value, label = "Copy" }: CopyButtonProps) {
  const [state, setState] = useState<CopyState>("idle");

  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => setState("idle"), 2000);
    return () => clearTimeout(timer);
  }, [state]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setState("copied");
    } catch {
      setState("failed");
    }
  }

  return (
    <button
      type="button"
      className="hb-btn hb-btn-quiet"
      aria-label={state === "idle" ? label : undefined}
      onClick={copy}
    >
      <span aria-live="polite">{WORDS[state]}</span>
    </button>
  );
}
