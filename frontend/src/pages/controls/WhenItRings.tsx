import { useState } from "react";
import { Link } from "react-router-dom";
import { SectionLabel } from "../../components/ui/Card";
import { ConfirmDialog } from "../../components/ui/ConfirmDialog";
import { ScheduleBar } from "../../components/ui/ScheduleBar";
import { useSupportedTimezones } from "../../hooks/useAllowedContacts";
import {
  endsTooLate,
  useRemoveSchedules,
  useSetSchedules,
} from "../../hooks/usePhoneSchedule";
import type {
  ScheduleInput,
  ScheduleResponse,
} from "../../types/parental-controls";
import { latestRingEnd, parseTime, toTimeString } from "../../utils/schedule";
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

/**
 * The starting hours for a phone in this timezone: the defaults, ending no
 * later than the server is known to accept there. The server still decides;
 * this only keeps the first offer from being one it turns down.
 */
function startingHours(timezone: string): WeekHours {
  const latest = latestRingEnd(timezone, new Date(), STEP);
  const fit = ({ start, end }: Hours): Hours => {
    const capped = Math.min(end, latest);
    return { start: Math.min(start, capped - STEP), end: capped };
  };
  return {
    weekday: fit(DEFAULT_HOURS.weekday),
    weekend: fit(DEFAULT_HOURS.weekend),
  };
}

/** How long after the last move of a slider the hours are saved. */
const SAVE_DELAY_MS = 600;

const SAVE_FAILED =
  "We couldn't save that, so it's back to how it was. Try again in a moment.";
/** The server turned the hours down: shown in place of its own wording. */
const TOO_LATE_TO_TURN_ON =
  "These hours end too late for this phone's carrier, so they are still off. Choose an earlier end time, then turn them on.";
const TOO_LATE_TO_CHANGE =
  "Those hours end too late for this phone's carrier, so they're back to how they were. Choose an earlier end time.";

/** What the phone should be using: hours, and whether they apply. */
interface Wanted {
  on: boolean;
  hours: WeekHours;
}

const sameHours = (a: WeekHours, b: WeekHours) =>
  (["weekday", "weekend"] as const).every(
    (type) => a[type].start === b[type].start && a[type].end === b[type].end,
  );
const sameWanted = (a: Wanted, b: Wanted) =>
  a.on === b.on && sameHours(a.hours, b.hours);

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

// Turning the hours off removes them from the server, which has no "paused"
// state. So the last hours are kept on this device, per phone, to bring back
// when the hours are turned on again. Without storage they last only until
// the page is reloaded: `keptInMemory` holds whatever storage refused, and
// is read first so that it is found again whether or not storage can be read.
const storageKey = (did: string) => `howdybox:ring-hours:${did}`;
const keptInMemory = new Map<string, WeekHours>();

function isHours(value: unknown): value is Hours {
  if (typeof value !== "object" || value === null) return false;
  const { start, end } = value as Record<string, unknown>;
  return (
    Number.isInteger(start) &&
    Number.isInteger(end) &&
    (start as number) >= 0 &&
    (end as number) <= LATEST_END &&
    (start as number) < (end as number)
  );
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

/** Forgets hours the server turned down, so they are not offered again. */
function forgetHours(did: string) {
  keptInMemory.delete(did);
  try {
    window.localStorage.removeItem(storageKey(did));
  } catch {
    // Nothing was stored there.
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
  // turned off on this device, or the starting hours for this timezone.
  const [offHours, setOffHours] = useState(
    () => readKeptHours(did) ?? startingHours(timezone),
  );
  /** Which control the save note belongs to. */
  const [changed, setChanged] = useState<"hours" | "switch">("switch");
  const [asking, setAsking] = useState(false);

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
    setSchedules(toSchedules(wanted.hours), {
      onSuccess: options.onSuccess,
      onError: (error) => {
        // Hours the server will not take must not be brought back later.
        if (endsTooLate(error)) forgetHours(did);
        options.onError(error);
      },
    });
  };
  const { value, state, error, write } = useLatestWrite(
    server,
    send,
    sameWanted,
  );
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

  const failure = !endsTooLate(error)
    ? SAVE_FAILED
    : on
      ? TOO_LATE_TO_CHANGE
      : TOO_LATE_TO_TURN_ON;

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
        error={failure}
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
              error={failure}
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
