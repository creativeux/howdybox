import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { SectionLabel } from "../../components/ui/Card";
import { ConfirmDialog } from "../../components/ui/ConfirmDialog";
import { ScheduleBar } from "../../components/ui/ScheduleBar";
import { useSupportedTimezones } from "../../hooks/useAllowedContacts";
import {
  useRemoveSchedules,
  useSetSchedules,
} from "../../hooks/usePhoneSchedule";
import type {
  ScheduleInput,
  ScheduleResponse,
} from "../../types/parental-controls";
import { parseTime, toTimeString } from "../../utils/schedule";
import { SaveNote } from "./SaveNote";
import { SwitchCard } from "./SwitchCard";
import type { SaveState } from "./useSavedSetting";

type DayType = "weekday" | "weekend";
interface Hours {
  start: number;
  end: number;
}
type WeekHours = Record<DayType, Hours>;

/** Shown when a phone has no hours saved: 7 AM to 8 PM, 8 AM to 9 PM. */
const DEFAULT_HOURS: WeekHours = {
  weekday: { start: 7 * 60, end: 20 * 60 },
  weekend: { start: 8 * 60, end: 21 * 60 },
};

/** How long after the last move of a slider the hours are saved. */
const SAVE_DELAY_MS = 600;

const SAVE_FAILED =
  "We couldn't save that, so it's back to how it was. Try again in a moment.";

function savedHours(
  schedules: readonly ScheduleResponse[],
  type: DayType,
): Hours {
  const found = schedules.find((s) => s.schedule_type === type);
  if (!found) return DEFAULT_HOURS[type];
  const start = parseTime(found.active_start);
  const end = parseTime(found.active_end);
  return start < end ? { start, end } : DEFAULT_HOURS[type];
}

function toSchedules(hours: WeekHours): ScheduleInput[] {
  return (["weekday", "weekend"] as const).map((type) => ({
    schedule_type: type,
    active_start: toTimeString(hours[type].start),
    active_end: toTimeString(hours[type].end),
  }));
}

/** The hours the phone rings, on weekdays and weekends. */
export function WhenItRings({
  did,
  schedules,
  timezone,
}: {
  did: string;
  schedules: readonly ScheduleResponse[];
  /** The phone's timezone id; the hours are in this zone. */
  timezone: string;
}) {
  const { setSchedules } = useSetSchedules(did);
  const { removeSchedules } = useRemoveSchedules(did);
  const { data: zones } = useSupportedTimezones(did);

  const [hours, setHours] = useState<WeekHours>(() => ({
    weekday: savedHours(schedules, "weekday"),
    weekend: savedHours(schedules, "weekend"),
  }));
  const [on, setOn] = useState(schedules.length > 0);
  const [hoursState, setHoursState] = useState<SaveState>("idle");
  const [switchState, setSwitchState] = useState<SaveState>("idle");
  const [asking, setAsking] = useState(false);

  // What the phone is known to be using, to go back to when a save fails.
  const saved = useRef({ hours, on });
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const waiting = useRef<WeekHours | null>(null);

  function cancelWaiting() {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    waiting.current = null;
  }

  // Leaving the screen mid-delay still saves the last change.
  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
      if (waiting.current) setSchedules(toSchedules(waiting.current));
      waiting.current = null;
    },
    [setSchedules],
  );

  function saveHours(next: WeekHours) {
    cancelWaiting();
    setHoursState("saving");
    setSwitchState("idle");
    setSchedules(toSchedules(next), {
      onSuccess: () => {
        saved.current = { hours: next, on: true };
        setHoursState("saved");
      },
      onError: () => {
        setHours(saved.current.hours);
        setHoursState("failed");
      },
    });
  }

  function changeHours(type: DayType, start: number, end: number) {
    const next = { ...hours, [type]: { start, end } };
    setHours(next);
    cancelWaiting();
    waiting.current = next;
    timer.current = setTimeout(() => saveHours(next), SAVE_DELAY_MS);
  }

  function turnOn() {
    setOn(true);
    setSwitchState("saving");
    setHoursState("idle");
    setSchedules(toSchedules(hours), {
      onSuccess: () => {
        saved.current = { hours, on: true };
        setSwitchState("saved");
      },
      onError: () => {
        setOn(saved.current.on);
        setSwitchState("failed");
      },
    });
  }

  function turnOff() {
    cancelWaiting();
    setOn(false);
    setSwitchState("saving");
    setHoursState("idle");
    removeSchedules(undefined, {
      onSuccess: () => {
        saved.current = { ...saved.current, on: false };
        setSwitchState("saved");
      },
      onError: () => {
        setOn(saved.current.on);
        setSwitchState("failed");
      },
    });
  }

  // A phone can have hours for only one kind of day; it then stays quiet on
  // the other. Any change here saves both.
  const unsaved: DayType | null =
    on && schedules.length === 1
      ? schedules[0].schedule_type === "weekday"
        ? "weekend"
        : "weekday"
      : null;
  const zone =
    zones?.find((z) => z.id === timezone)?.label ??
    timezone.replaceAll("_", " ");

  return (
    <section className="fa-stack">
      <SectionLabel>When it rings</SectionLabel>
      <ScheduleBar
        label="Weekdays"
        start={hours.weekday.start}
        end={hours.weekday.end}
        disabled={!on}
        onChange={(start, end) => changeHours("weekday", start, end)}
      />
      <ScheduleBar
        label="Weekends"
        start={hours.weekend.start}
        end={hours.weekend.end}
        disabled={!on}
        onChange={(start, end) => changeHours("weekend", start, end)}
      />
      {(hoursState === "saved" || hoursState === "failed") && (
        <p className="fa-small">
          <SaveNote state={hoursState} error={SAVE_FAILED} />
        </p>
      )}
      {unsaved && (
        <p className="fa-small">
          No {unsaved} hours are saved yet, so the phone does not ring on{" "}
          {unsaved}s. Change either set of hours to save both.
        </p>
      )}
      <SwitchCard
        label="Use these hours"
        checked={on}
        onChange={(next) => (next ? turnOn() : setAsking(true))}
        description={
          <>
            {on
              ? "Outside these hours the phone does not ring."
              : "The phone rings at any hour."}{" "}
            <SaveNote state={switchState} error={SAVE_FAILED} />
          </>
        }
      />
      <p className="fa-small">
        Hours are in {zone}. Change the timezone in{" "}
        <Link className="hb-link" to="/settings/phone">
          Settings, Your phone
        </Link>
        .
      </p>
      {asking && (
        <ConfirmDialog
          title="Stop using these hours?"
          confirmLabel="Turn off"
          tone="danger"
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false);
            turnOff();
          }}
        >
          <p>What will change:</p>
          <ul>
            <li>The phone can ring at any hour, day or night.</li>
            <li>Your list of who can call stays the same.</li>
            <li>You can turn the hours back on here at any time.</li>
          </ul>
        </ConfirmDialog>
      )}
    </section>
  );
}
