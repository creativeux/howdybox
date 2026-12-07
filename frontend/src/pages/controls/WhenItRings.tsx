import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { SectionLabel } from "../../components/ui/Card";
import { ConfirmDialog } from "../../components/ui/ConfirmDialog";
import { ScheduleBar } from "../../components/ui/ScheduleBar";
import { useSupportedTimezones } from "../../hooks/useAllowedContacts";
import {
  hoursTurnedDown,
  useRemoveSchedules,
  useSetSchedules,
} from "../../hooks/usePhoneSchedule";
import type {
  ScheduleInput,
  ScheduleResponse,
} from "../../types/parental-controls";
import {
  earliestRingStart,
  fitRingHours,
  latestRingEnd,
  parseTime,
  ringHoursFault,
  ringHoursFaultSide,
  toTimeString,
  type RingHoursFault,
} from "../../utils/schedule";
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
 * The starting hours for a phone in this timezone: the defaults, starting no
 * earlier and ending no later than the server is known to accept there. The
 * server still decides; this only keeps the first offer from being one it
 * turns down. Every bar with nothing saved behind it shows these, never the
 * plain defaults.
 */
function startingHours(timezone: string): WeekHours {
  const now = new Date();
  return {
    weekday: fitRingHours(DEFAULT_HOURS.weekday, timezone, now, STEP),
    weekend: fitRingHours(DEFAULT_HOURS.weekend, timezone, now, STEP),
  };
}

/** How long after the last move of a slider the hours are saved. */
const SAVE_DELAY_MS = 600;

const SAVE_FAILED =
  "We couldn't save that, so it's back to how it was. Try again in a moment.";
const DAY_TYPES = ["weekday", "weekend"] as const;

/**
 * The server turned the hours down: shown in place of its own wording, which
 * is one sentence for both sides. Which side, and which bar, is worked out
 * from the hours that were sent.
 */
function turnedDownMessage(
  sent: WeekHours | null,
  timezone: string,
  on: boolean,
): string {
  const now = new Date();
  const faults = DAY_TYPES.map((type) => ({
    type,
    fault: sent ? ringHoursFault(sent[type], timezone, now, STEP) : null,
  })).filter(
    (found): found is { type: DayType; fault: RingHoursFault } =>
      found.fault !== null,
  );
  // Hours that look fine from here: go by the side this timezone can fail on.
  const fault = faults[0]?.fault ?? ringHoursFaultSide(timezone, now);
  // Name the bar only when exactly one of the two is at fault.
  const which =
    faults.length === 1
      ? faults[0].type === "weekday"
        ? "Weekday hours"
        : "Weekend hours"
      : on
        ? "Those hours"
        : "These hours";
  const [problem, remedy] =
    fault === "starts_too_early"
      ? ["start too early", "Choose a later start time"]
      : ["end too late", "Choose an earlier end time"];
  return on
    ? `${which} ${problem} for this phone's carrier, so they're back to how they were. ${remedy}.`
    : `${which} ${problem} for this phone's carrier, so they are still off. ${remedy}, then turn them on.`;
}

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
 * The hours a bar shows while the hours are on: the saved ones, or `starting`
 * for a kind of day with nothing saved (or with hours no slider can show).
 */
function savedHours(
  schedules: readonly ScheduleResponse[],
  type: DayType,
  starting: WeekHours,
): Hours {
  const found = schedules.find((s) => s.schedule_type === type);
  if (!found) return starting[type];
  const start = parseTime(found.active_start);
  const end = parseTime(found.active_end);
  return start < end ? { start, end } : starting[type];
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
  /** The hours the server last turned down, to say what was wrong with them. */
  const [turnedDown, setTurnedDown] = useState<WeekHours | null>(null);

  // A kind of day with nothing saved shows the starting hours for this
  // timezone, as an unsaved phone does: any change saves both kinds, so the
  // one not touched must also be hours the server accepts.
  const starting = useMemo(() => startingHours(timezone), [timezone]);
  const server: Wanted =
    schedules.length > 0
      ? {
          on: true,
          hours: {
            weekday: savedHours(schedules, "weekday", starting),
            weekend: savedHours(schedules, "weekend", starting),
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
        if (hoursTurnedDown(error)) {
          forgetHours(did);
          setTurnedDown(wanted.hours);
        }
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

  const failure = hoursTurnedDown(error)
    ? turnedDownMessage(turnedDown, timezone, on)
    : SAVE_FAILED;

  // A phone can have hours for only one kind of day; it then stays quiet on
  // the other. Any change here saves both.
  const unsaved: DayType | null =
    on && schedules.length === 1
      ? schedules[0].schedule_type === "weekday"
        ? "weekend"
        : "weekday"
      : null;
  // The knobs stop where the carrier's day does in this timezone, so hours it
  // would turn down can't be chosen. Hours already further out (saved before
  // a clock change moved the limit) stay where they are and can only come in.
  const now = new Date();
  const earliest = earliestRingStart(timezone, now, STEP);
  const latest = latestRingEnd(timezone, now, STEP);
  const limits = (type: DayType) => ({
    min: Math.min(earliest, hours[type].start),
    max: Math.max(latest, hours[type].end),
  });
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
        {...limits("weekday")}
        onChange={(start, end) => changeHours("weekday", start, end)}
      />
      <ScheduleBar
        label="Weekends"
        start={hours.weekend.start}
        end={hours.weekend.end}
        step={STEP}
        {...limits("weekend")}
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
