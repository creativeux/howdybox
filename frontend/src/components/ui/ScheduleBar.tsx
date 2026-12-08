import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { formatClock, formatRingEnd } from "../../utils/schedule";

const DAY = 24 * 60;

export interface ScheduleBarProps {
  /** Names the days this bar covers: "Weekdays". */
  label: string;
  /** When the phone starts ringing, in minutes after midnight. */
  start: number;
  /**
   * When the phone stops ringing, in minutes after midnight. At or before
   * `start`, the hours run overnight and end the next day.
   */
  end: number;
  onChange: (start: number, end: number) => void;
  /** Minutes each move snaps to. */
  step?: number;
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
 * slider: drag it, or use the arrow keys (Page Up / Page Down move an hour,
 * Home and End go to the ends of the day).
 *
 * Either end can be anywhere in the day. With the end before the start the
 * hours run overnight ("7:00 PM to 7:00 AM the next morning"), and the track
 * shows them as the evening and the morning parts. The two ends can never be
 * the same time. A key that would carry one end onto or past the other stops
 * it a step short, and says so to a screen reader; a fresh press the same way
 * takes it across. Holding a key down never crosses. That turns day
 * hours into night hours (or back) only on purpose, never by one stray press,
 * and each change saves at once.
 *
 * A press picks the nearer knob. Where the knobs overlap, the later one in
 * the page would always win, so a press between their centres (or anywhere
 * on them once they are a single step apart) waits for the first movement:
 * left takes the knob on the left, right the one on the right.
 */
export function ScheduleBar({
  label,
  start,
  end,
  onChange,
  step = 15,
  disabled = false,
}: ScheduleBarProps) {
  const track = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  // The knob a key last stopped short of the other one, and which way it was
  // going: the next press the same way crosses.
  const held = useRef<{ knob: Knob; dir: 1 | -1 } | null>(null);
  // Said by a screen reader when a key stops short of the other end.
  const [hint, setHint] = useState("");

  function release() {
    held.current = null;
    setHint("");
  }
  const max = DAY - step;

  /**
   * Moves a knob to `minutes`, snapped and kept within the day. Landing on
   * the other knob does nothing, unless `skip` says which way to step past.
   */
  function move(knob: Knob, minutes: number, skip?: 1 | -1) {
    const other = knob === "start" ? end : start;
    let next = Math.min(Math.max(Math.round(minutes / step) * step, 0), max);
    if (next === other) {
      if (skip === undefined) return;
      next += skip * step;
      if (next < 0 || next > max) return;
    }
    if (knob === "start" && next !== start) onChange(next, end);
    if (knob === "end" && next !== end) onChange(start, next);
  }

  function onKeyDown(e: KeyboardEvent, knob: Knob) {
    const value = knob === "start" ? start : end;
    const targets: Record<string, [number, 1 | -1]> = {
      ArrowRight: [value + step, 1],
      ArrowUp: [value + step, 1],
      ArrowLeft: [value - step, -1],
      ArrowDown: [value - step, -1],
      PageUp: [value + 60, 1],
      PageDown: [value - 60, -1],
      Home: [0, 1],
      End: [max, -1],
    };
    if (!(e.key in targets)) return;
    e.preventDefault();
    const [to, skip] = targets[e.key];
    const other = knob === "start" ? end : start;
    const target = Math.min(Math.max(Math.round(to / step) * step, 0), max);
    // Which way the knob travels.
    const dir = target > value ? 1 : -1;
    const crosses =
      target !== value &&
      (dir === 1
        ? value < other && other <= target
        : target <= other && other < value);
    if (crosses) {
      const short = other - dir * step;
      // A held-down key repeats; only a fresh press may cross.
      const again =
        !e.repeat &&
        held.current?.knob === knob &&
        held.current.dir === dir &&
        value === short;
      if (!again) {
        // Stop next to the other end; the next press this way crosses it.
        held.current = { knob, dir };
        setHint(
          start < end
            ? "Press again to make these hours run overnight."
            : "Press again to end these hours the same day.",
        );
        if (short !== value) move(knob, short);
        return;
      }
    }
    release();
    move(knob, to, skip);
  }

  function grab(knob: Knob) {
    track.current?.querySelector<HTMLElement>(`[data-knob="${knob}"]`)?.focus();
  }

  /** The knob further left on the track, and the one further right. */
  const leftKnob: Knob = start <= end ? "start" : "end";
  const rightKnob: Knob = leftKnob === "start" ? "end" : "start";

  function onPointerDown(e: PointerEvent<HTMLDivElement>) {
    if (disabled || !(e.target as Element).closest("[data-knob]")) return;
    release();
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width === 0) return;
    const x = e.clientX - rect.left;
    const leftX = (Math.min(start, end) / DAY) * rect.width;
    const rightX = (Math.max(start, end) / DAY) * rect.width;
    let knob: Knob | null;
    if (Math.abs(end - start) <= step) {
      // A press on two knobs a step apart: let the direction pick.
      knob = null;
    } else if (rightX - leftX >= KNOB_WIDTH) {
      knob = x < (leftX + rightX) / 2 ? leftKnob : rightKnob;
    } else {
      knob = x <= leftX ? leftKnob : x >= rightX ? rightKnob : null;
    }
    drag.current = { pointerId: e.pointerId, knob, startX: e.clientX };
    // Capture keeps the drag alive off the track; the press would otherwise
    // focus whichever knob is on top, so focus the chosen one instead.
    e.currentTarget.setPointerCapture?.(e.pointerId);
    e.preventDefault();
    grab(knob ?? rightKnob);
  }

  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (!current || current.pointerId !== e.pointerId) return;
    if (current.knob === null) {
      const travel = e.clientX - current.startX;
      if (Math.abs(travel) < SLOP) return;
      current.knob = travel < 0 ? leftKnob : rightKnob;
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
  // Overnight hours show as two parts: from the start to the end of the
  // track, and from its beginning to the end (none when that is midnight).
  const parts: [number, number][] =
    start < end
      ? [[start, end]]
      : [[start, DAY], ...(end > 0 ? [[0, end] as [number, number]] : [])];

  const knob = (which: Knob, value: number, name: string, text: string) => (
    <button
      type="button"
      className="hb-knob"
      data-knob={which}
      style={{ left: percent(value), touchAction: "none" }}
      role="slider"
      aria-label={`${label}: ${name}`}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={value}
      aria-valuetext={text}
      aria-orientation="horizontal"
      disabled={disabled}
      onKeyDown={(e) => onKeyDown(e, which)}
      onBlur={release}
    />
  );

  return (
    <div className="hb-card hb-sched">
      <div className="hb-sched-head">
        <b>{label}</b>
        <span className="hb-mono">
          {formatClock(start)} – {formatRingEnd(start, end)}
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
        {parts.map(([from, to]) => (
          <div
            key={from}
            className="hb-sched-range"
            style={{ left: percent(from), right: percent(DAY - to) }}
          />
        ))}
        {knob("start", start, "phone starts ringing", formatClock(start))}
        {knob("end", end, "phone stops ringing", formatRingEnd(start, end))}
      </div>
      <p className="sr-only" role="status">
        {hint}
      </p>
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
