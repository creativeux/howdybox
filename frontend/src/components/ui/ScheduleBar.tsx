import { useRef, type KeyboardEvent, type PointerEvent } from "react";
import { formatClock } from "../../utils/schedule";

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
  /** The earliest `start` allowed. */
  min?: number;
  /** The latest `end` allowed. */
  max?: number;
  disabled?: boolean;
}

type Knob = "start" | "end";

/** Width of a knob in ds.css: closer than this, one knob covers the other. */
const KNOB_WIDTH = 28;
/** Pixels of travel that settle which of two overlapping knobs was meant. */
const SLOP = 3;

interface Drag {
  pointerId: number;
  /** Not known until the pointer moves, when the knobs overlap. */
  knob: Knob | null;
  startX: number;
}

/**
 * The hours a phone rings, as a range on a day-long track. Each end is a
 * slider: drag it, or use the arrow keys (Page Up / Page Down move an hour).
 *
 * A press picks the nearer knob. Where the knobs overlap, the later one in
 * the page would always win, so a press between their centres (or anywhere
 * on them once they are a single step apart) waits for the first movement:
 * left takes the start, right takes the end.
 */
export function ScheduleBar({
  label,
  start,
  end,
  onChange,
  step = 15,
  min = 0,
  max = DAY - step,
  disabled = false,
}: ScheduleBarProps) {
  const track = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);

  function move(knob: Knob, minutes: number) {
    const snapped = Math.round(minutes / step) * step;
    if (knob === "start") {
      const next = Math.min(Math.max(snapped, min), end - step);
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
      Home: min,
      End: max,
    };
    if (!(e.key in targets)) return;
    e.preventDefault();
    move(knob, targets[e.key]);
  }

  function grab(knob: Knob) {
    track.current?.querySelector<HTMLElement>(`[data-knob="${knob}"]`)?.focus();
  }

  function onPointerDown(e: PointerEvent<HTMLDivElement>) {
    if (disabled || !(e.target as Element).closest("[data-knob]")) return;
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width === 0) return;
    const x = e.clientX - rect.left;
    const startX = (start / DAY) * rect.width;
    const endX = (end / DAY) * rect.width;
    let knob: Knob | null;
    if (end - start <= step) {
      // Each knob can only move away from the other: let the direction pick.
      knob = null;
    } else if (endX - startX >= KNOB_WIDTH) {
      knob = x < (startX + endX) / 2 ? "start" : "end";
    } else {
      knob = x <= startX ? "start" : x >= endX ? "end" : null;
    }
    drag.current = { pointerId: e.pointerId, knob, startX: e.clientX };
    // Capture keeps the drag alive off the track; the press would otherwise
    // focus whichever knob is on top, so focus the chosen one instead.
    e.currentTarget.setPointerCapture?.(e.pointerId);
    e.preventDefault();
    grab(knob ?? "end");
  }

  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (!current || current.pointerId !== e.pointerId) return;
    if (current.knob === null) {
      const travel = e.clientX - current.startX;
      if (Math.abs(travel) < SLOP) return;
      current.knob = travel < 0 ? "start" : "end";
      grab(current.knob);
    }
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width === 0) return;
    move(current.knob, ((e.clientX - rect.left) / rect.width) * DAY);
  }

  function onPointerEnd(e: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointerId === e.pointerId) drag.current = null;
  }

  const percent = (minutes: number) => `${(minutes / DAY) * 100}%`;

  const knob = (which: Knob, value: number, name: string) => (
    <button
      type="button"
      className="hb-knob"
      data-knob={which}
      style={{ left: percent(value), touchAction: "none" }}
      role="slider"
      aria-label={`${label}: ${name}`}
      aria-valuemin={which === "start" ? min : start + step}
      aria-valuemax={which === "start" ? end - step : max}
      aria-valuenow={value}
      aria-valuetext={formatClock(value)}
      aria-orientation="horizontal"
      disabled={disabled}
      onKeyDown={(e) => onKeyDown(e, which)}
    />
  );

  return (
    <div className="hb-card hb-sched">
      <div className="hb-sched-head">
        <b>{label}</b>
        <span className="hb-mono">
          {formatClock(start)} – {formatClock(end)}
        </span>
      </div>
      <div
        className="hb-sched-track"
        ref={track}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerEnd}
        onPointerCancel={onPointerEnd}
        onLostPointerCapture={onPointerEnd}
      >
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
