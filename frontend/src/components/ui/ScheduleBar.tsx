import { useRef, type KeyboardEvent, type PointerEvent } from "react";
import { formatMinutes } from "./formatMinutes";

const DAY = 24 * 60;

export interface ScheduleBarProps {
  /** Names the days this bar covers: "Weekdays". */
  label: string;
  /** When the phone starts ringing, in minutes after midnight. */
  start: number;
  /** When the phone stops ringing, in minutes after midnight. */
  end: number;
  onChange: (start: number, end: number) => void;
  /** Minutes each move snaps to. */
  step?: number;
  /** The latest `end` allowed. */
  max?: number;
  disabled?: boolean;
}

type Knob = "start" | "end";

/**
 * The hours a phone rings, as a range on a day-long track. Each end is a
 * slider: drag it, or use the arrow keys (Page Up / Page Down move an hour).
 */
export function ScheduleBar({
  label,
  start,
  end,
  onChange,
  step = 15,
  max = DAY - step,
  disabled = false,
}: ScheduleBarProps) {
  const track = useRef<HTMLDivElement>(null);

  function move(knob: Knob, minutes: number) {
    const snapped = Math.round(minutes / step) * step;
    if (knob === "start") {
      const next = Math.min(Math.max(snapped, 0), end - step);
      if (next !== start) onChange(next, end);
    } else {
      const next = Math.max(Math.min(snapped, max), start + step);
      if (next !== end) onChange(start, next);
    }
  }

  function onKeyDown(e: KeyboardEvent, knob: Knob) {
    const value = knob === "start" ? start : end;
    const targets: Record<string, number> = {
      ArrowRight: value + step,
      ArrowUp: value + step,
      ArrowLeft: value - step,
      ArrowDown: value - step,
      PageUp: value + 60,
      PageDown: value - 60,
      Home: 0,
      End: max,
    };
    if (!(e.key in targets)) return;
    e.preventDefault();
    move(knob, targets[e.key]);
  }

  function onPointerMove(e: PointerEvent<HTMLButtonElement>, knob: Knob) {
    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
    const rect = track.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return;
    move(knob, ((e.clientX - rect.left) / rect.width) * DAY);
  }

  const percent = (minutes: number) => `${(minutes / DAY) * 100}%`;

  const knob = (which: Knob, value: number, name: string) => (
    <button
      type="button"
      className="hb-knob"
      style={{ left: percent(value), touchAction: "none" }}
      role="slider"
      aria-label={`${label}: ${name}`}
      aria-valuemin={which === "start" ? 0 : start + step}
      aria-valuemax={which === "start" ? end - step : max}
      aria-valuenow={value}
      aria-valuetext={formatMinutes(value)}
      aria-orientation="horizontal"
      disabled={disabled}
      onKeyDown={(e) => onKeyDown(e, which)}
      onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
      onPointerMove={(e) => onPointerMove(e, which)}
    />
  );

  return (
    <div className="hb-card hb-sched">
      <div className="hb-sched-head">
        <b>{label}</b>
        <span className="hb-mono">
          {formatMinutes(start)} – {formatMinutes(end)}
        </span>
      </div>
      <div className="hb-sched-track" ref={track}>
        <div
          className="hb-sched-range"
          style={{ left: percent(start), right: percent(DAY - end) }}
        />
        {knob("start", start, "phone starts ringing")}
        {knob("end", end, "phone stops ringing")}
      </div>
      <div className="hb-sched-ticks" aria-hidden="true">
        <span>12a</span>
        <span>6a</span>
        <span>12p</span>
        <span>6p</span>
        <span>12a</span>
      </div>
    </div>
  );
}
