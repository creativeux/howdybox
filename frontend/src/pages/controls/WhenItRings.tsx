import { useState } from "react";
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
import { useLatestWrite, type Save } from "./useSavedSetting";

type DayType = "weekday" | "weekend";
interface Hours {
  start: number;
  end: number;
}
type WeekHours = Record<DayType, Hours>;

/** Minutes each move of a slider snaps to. */
const STEP = 15;
/** The latest end a slider can produce. */
const LATEST_END = 24 * 60 - STEP;

/** Offered when a phone has no hours saved: 7 AM to 8 PM, 8 AM to 9 PM. */
const DEFAULT_HOURS: WeekHours = {
  weekday: { start: 7 * 60, end: 20 * 60 },
  weekend: { start: 8 * 60, end: 21 * 60 },
};

/** How long after the last move of a slider the hours are saved. */
const SAVE_DELAY_MS = 600;

const SAVE_FAILED =
  "We couldn't save that, so it's back to how it was. Try again in a moment.";
const DAY_TYPES = ["weekday", "weekend"] as const;

/** What the phone should be using: hours, and whether they apply. */
interface Wanted {
  on: boolean;
  hours: WeekHours;
}

const sameHours = (a: WeekHours, b: WeekHours) =>
  DAY_TYPES.every(
    (type) => a[type].start === b[type].start && a[type].end === b[type].end,
  );
const sameWanted = (a: Wanted, b: Wanted) =>
  a.on === b.on && sameHours(a.hours, b.hours);

/**
 * The hours a bar shows while the hours are on: the saved ones (an end at
 * or before the start runs overnight), or the defaults for a kind of day
 * with nothing saved (or with hours that are empty).
 */
function savedHours(
  schedules: readonly ScheduleResponse[],
  type: DayType,
): Hours {
  const found = schedules.find((s) => s.schedule_type === type);
  if (!found) return DEFAULT_HOURS[type];
  const hours = {
    start: parseTime(found.active_start),
    end: parseTime(found.active_end),
  };
  return hours.start !== hours.end ? hours : DEFAULT_HOURS[type];
}

function toSchedules(hours: WeekHours): ScheduleInput[] {
  return DAY_TYPES.map((type) => ({
    schedule_type: type,
    active_start: toTimeString(hours[type].start),
    active_end: toTimeString(hours[type].end),
  }));
}

// Turning the hours off removes them from the server, which has no "paused"
// state. So the last hours are kept on this device, per phone, to bring back
// when the hours are turned on again. Without storage they last only until
// the page is reloaded: `keptInMemory` holds whatever storage refused, and
// is read first so that it is found again whether or not storage can be read.
const storageKey = (did: string) => `howdybox:ring-hours:${did}`;
const keptInMemory = new Map<string, WeekHours>();

/** Hours a slider can show: both ends in the day, never the same time. */
function isHours(value: unknown): value is Hours {
  if (typeof value !== "object" || value === null) return false;
  const { start, end } = value as Record<string, unknown>;
  const onTrack = (t: unknown) =>
    Number.isInteger(t) && (t as number) >= 0 && (t as number) <= LATEST_END;
  return onTrack(start) && onTrack(end) && start !== end;
}

/** Whether this browser can keep the hours past a reload. */
function canKeepHours(): boolean {
  try {
    const probe = "howdybox:probe";
    window.localStorage.setItem(probe, "1");
    window.localStorage.removeItem(probe);
    return true;
  } catch {
    return false;
  }
}

function readKeptHours(did: string): WeekHours | null {
  const inMemory = keptInMemory.get(did);
  if (inMemory) return inMemory;
  try {
    const raw = window.localStorage.getItem(storageKey(did));
    const parsed: unknown = raw ? JSON.parse(raw) : null;
    if (typeof parsed === "object" && parsed !== null) {
      const { weekday, weekend } = parsed as Record<string, unknown>;
      if (isHours(weekday) && isHours(weekend)) {
        return {
          weekday: { start: weekday.start, end: weekday.end },
          weekend: { start: weekend.start, end: weekend.end },
        };
      }
    }
    return null;
  } catch {
    // Storage is unavailable (or holds something unreadable).
    return null;
  }
}

function keepHours(did: string, hours: WeekHours) {
  try {
    window.localStorage.setItem(storageKey(did), JSON.stringify(hours));
    keptInMemory.delete(did);
  } catch {
    keptInMemory.set(did, hours);
  }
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

  // The hours on the sliders while the hours are off: nothing is saved for
  // them on the server, so they live here. They start as the hours last
  // turned off on this device, or the defaults.
  const [offHours, setOffHours] = useState(
    () => readKeptHours(did) ?? DEFAULT_HOURS,
  );
  /** Which control the save note belongs to. */
  const [changed, setChanged] = useState<"hours" | "switch">("switch");
  const [asking, setAsking] = useState(false);

  // A kind of day with nothing saved shows the defaults, as an unsaved phone
  // does (any change saves both kinds).
  const server: Wanted =
    schedules.length > 0
      ? {
          on: true,
          hours: {
            weekday: savedHours(schedules, "weekday"),
            weekend: savedHours(schedules, "weekend"),
          },
        }
      : { on: false, hours: offHours };

  // Every change goes through one writer: one request at a time (setting the
  // hours and removing them never overlap), the latest choice wins, and
  // "Saved." means the server holds what is shown.
  const send: Save<Wanted> = (wanted, options) => {
    if (!wanted.on) {
      removeSchedules(undefined, options);
      return;
    }
    setSchedules(toSchedules(wanted.hours), options);
  };
  const { value, state, write } = useLatestWrite(server, send, sameWanted);
  const on = value.on;
  // While off, the sliders are the parent's to set before turning on.
  const hours = on ? value.hours : offHours;

  function changeHours(type: DayType, start: number, end: number) {
    const next = { ...hours, [type]: { start, end } };
    if (!on) {
      // Nothing to save until the hours are turned on.
      setOffHours(next);
      return;
    }
    setChanged("hours");
    write({ on: true, hours: next }, SAVE_DELAY_MS);
  }

  function turnOn() {
    setChanged("switch");
    write({ on: true, hours });
  }

  function turnOff() {
    keepHours(did, hours);
    setOffHours(hours);
    setChanged("switch");
    write({ on: false, hours });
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
        step={STEP}
        onChange={(start, end) => changeHours("weekday", start, end)}
      />
      <ScheduleBar
        label="Weekends"
        start={hours.weekend.start}
        end={hours.weekend.end}
        step={STEP}
        onChange={(start, end) => changeHours("weekend", start, end)}
      />
      <SaveNote
        block
        state={changed === "hours" ? state : "idle"}
        error={SAVE_FAILED}
      />
      {unsaved && (
        <p className="fa-small">
          No {unsaved} hours are saved yet, so the phone does not ring on{" "}
          {unsaved}s. Change either set of hours to save both.
        </p>
      )}
      <SwitchCard
        label="Use these hours"
        checked={on}
        onChange={(next) => {
          if (next) turnOn();
          else setAsking(true);
        }}
        description={
          <>
            {on
              ? "Outside these hours the phone does not ring."
              : "The phone rings at any hour. Set the hours above, then turn this on to use them."}{" "}
            <SaveNote
              state={changed === "switch" ? state : "idle"}
              error={SAVE_FAILED}
            />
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
            <li>
              {canKeepHours()
                ? "These hours are kept on this device, so you can turn them back on here."
                : "This browser can't keep these hours. If you turn hours back on later, you may need to set them again."}
            </li>
          </ul>
        </ConfirmDialog>
      )}
    </section>
  );
}
