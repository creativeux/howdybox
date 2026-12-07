import { useState } from "react";
import { Link } from "react-router-dom";
import { CallRow } from "../components/CallRow";
import { SetupPrompt } from "../components/SetupPrompt";
import { Page } from "../components/shell/AppShell";
import { Button } from "../components/ui/Button";
import { SectionLabel } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { Field } from "../components/ui/Field";
import { Icon } from "../components/ui/Icon";
import { List } from "../components/ui/ListRow";
import { Menu } from "../components/ui/Menu";
import { Notice } from "../components/ui/Notice";
import { SegmentedControl } from "../components/ui/SegmentedControl";
import { useCallLog } from "../hooks/useCallLog";
import { useHasPhone } from "../hooks/useHasPhone";
import { useParentalControls } from "../hooks/useParentalControls";
import { useSelectedPhone } from "../hooks/useSelectedPhone";
import { callTime, dayKey, groupCallsByDay } from "../utils/calls";
import { isDialableNumber } from "../utils/phone";

const PAGE_SIZE = 25;

type Range = "7" | "30" | "custom";
type Show = "all" | "missed" | "not_on_list";

const RANGES: { value: Range; label: string }[] = [
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "custom", label: "Choose dates" },
];

const SHOW = [
  { value: "all", label: "All" },
  { value: "missed", label: "Missed" },
  { value: "not_on_list", label: "Not on the list" },
] as const;

/** The browser's own timezone, for a phone that has none set. */
function browserZone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone;
  } catch {
    return undefined;
  }
}

/** A "YYYY-MM-DD" day moved by whole calendar days. */
function shiftDay(day: string, days: number): string {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** The calendar day in a timezone, some days ago, as "YYYY-MM-DD". */
function localDay(daysAgo: number, timezone: string | undefined): string {
  return shiftDay(dayKey(new Date(), timezone), -daysAgo);
}

/** Every call in and out, newest first, grouped by day. */
export function Calls() {
  const hasPhone = useHasPhone();
  const { selectedDid } = useSelectedPhone();
  const controls = useParentalControls(selectedDid ?? "");
  // The days a parent picks are days where the phone is, the same days the
  // headings below are grouped by.
  const timezone = controls.data?.timezone || browserZone();

  const [range, setRange] = useState<Range>("7");
  // Unset until the parent picks: the defaults depend on the phone's zone,
  // which is not known on the first render.
  const [pickedFrom, setPickedFrom] = useState<string | null>(null);
  const [pickedTo, setPickedTo] = useState<string | null>(null);
  const customFrom = pickedFrom ?? localDay(7, timezone);
  const customTo = pickedTo ?? localDay(0, timezone);
  const [show, setShow] = useState<Show>("all");
  const [visible, setVisible] = useState(PAGE_SIZE);

  const dateFrom =
    range === "custom" ? customFrom : localDay(Number(range), timezone);
  const dateTo = range === "custom" ? customTo : localDay(0, timezone);
  // A typed date gets past the pickers' min and max, and a cleared one is
  // empty: say so here rather than ask the server for no days at all.
  const badRange =
    range === "custom" && (!customFrom || !customTo || customFrom > customTo);
  // The zone goes with the dates, so the server keeps exactly those days
  // where the phone is. Wait for the phone's zone so the first request is
  // already the right one. With no phone yet there are no calls to ask for:
  // the page shows the setup prompt instead.
  const { data, isLoading, isError, refetch } = useCallLog(
    {
      dateFrom,
      dateTo,
      disposition: show === "missed" ? "missed" : undefined,
      reason: show === "not_on_list" ? "not_on_list" : undefined,
      did: selectedDid,
      timezone,
    },
    hasPhone === true && !controls.isLoading && !badRange,
  );

  if (hasPhone === false) {
    return (
      <Page narrow>
        <SetupPrompt />
      </Page>
    );
  }

  const calls = data?.calls ?? [];
  const groups = groupCallsByDay(calls.slice(0, visible), timezone);
  const isFiltered = show !== "all" || range !== "7";
  const reset = () => setVisible(PAGE_SIZE);

  return (
    <Page narrow>
      <h1 className="fa-h1">Calls</h1>
      <div className="fa-stack" style={{ gap: 12 }}>
        <Menu
          label="Which days"
          role="listbox"
          align="start"
          triggerClassName="fa-switcher"
          trigger={
            <>
              <span>{RANGES.find((r) => r.value === range)?.label}</span>
              <Icon name="chevron-down" size={16} />
            </>
          }
        >
          {(close) =>
            RANGES.map((r) => (
              <button
                key={r.value}
                type="button"
                role="option"
                aria-selected={r.value === range}
                onClick={() => {
                  setRange(r.value);
                  reset();
                  close();
                }}
              >
                {r.label}
              </button>
            ))
          }
        </Menu>
        {range === "custom" && (
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "1fr 1fr",
              gap: 12,
            }}
          >
            <Field
              label="From"
              type="date"
              value={customFrom}
              max={customTo}
              onChange={(e) => {
                setPickedFrom(e.target.value);
                reset();
              }}
            />
            <Field
              label="To"
              type="date"
              value={customTo}
              min={customFrom}
              onChange={(e) => {
                setPickedTo(e.target.value);
                reset();
              }}
            />
          </div>
        )}
        <SegmentedControl
          label="Show"
          segments={SHOW}
          value={show}
          onChange={(value) => {
            setShow(value);
            reset();
          }}
        />
      </div>

      {badRange ? (
        <Notice tone="warning" title="Check the dates.">
          Choose a start date on or before the end date.
        </Notice>
      ) : isError ? (
        <Notice
          tone="danger"
          title="We couldn't load the calls."
          action={<Button onClick={() => void refetch()}>Try again</Button>}
        >
          Your call history is safe. This is about the app, not the phone.
        </Notice>
      ) : isLoading || controls.isLoading ? (
        <p className="hb-muted" role="status">
          Loading calls…
        </p>
      ) : calls.length === 0 ? (
        isFiltered ? (
          <EmptyState icon="phone" title="No calls match">
            Nothing in these days fits what you chose to show.
          </EmptyState>
        ) : (
          <EmptyState icon="phone" title="No calls yet">
            The bells are ready when they are. Every call in or out will show up
            here with who it was and how long they talked.
          </EmptyState>
        )
      ) : (
        <>
          {groups.map((group) => (
            <section key={group.day} className="fa-stack">
              <SectionLabel>{group.day}</SectionLabel>
              <List>
                {group.calls.map((call) => (
                  <CallRow
                    key={call.id}
                    call={call}
                    when={callTime(call.date, timezone)}
                    action={
                      // Someone the phone turned away, who isn't a contact
                      // yet: one tap to let them through next time. A caller
                      // who hid their number has nothing to add.
                      call.reason === "not_on_list" &&
                      !call.contact_name &&
                      isDialableNumber(call.phone_number) ? (
                        <Link
                          className="fa-textlink"
                          to={`/controls?add=${encodeURIComponent(call.phone_number)}`}
                        >
                          Add to who can call
                        </Link>
                      ) : undefined
                    }
                  />
                ))}
              </List>
            </section>
          ))}
          {visible < calls.length && (
            <Button block onClick={() => setVisible((n) => n + PAGE_SIZE)}>
              Show more calls
            </Button>
          )}
        </>
      )}
    </Page>
  );
}
