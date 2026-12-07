import { useState } from "react";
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
import { callTime, groupCallsByDay } from "../utils/calls";

const PAGE_SIZE = 25;

type Range = "7" | "30" | "custom";
type Show = "all" | "missed";

const RANGES: { value: Range; label: string }[] = [
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "custom", label: "Choose dates" },
];

const SHOW = [
  { value: "all", label: "All" },
  { value: "missed", label: "Missed" },
] as const;

function isoDay(daysAgo: number): string {
  const d = new Date();
  d.setDate(d.getDate() - daysAgo);
  return d.toISOString().slice(0, 10);
}

/** Every call in and out, newest first, grouped by day. */
export function Calls() {
  const hasPhone = useHasPhone();
  const { selectedDid } = useSelectedPhone();
  const controls = useParentalControls(selectedDid ?? "");
  const timezone = controls.data?.timezone;

  const [range, setRange] = useState<Range>("7");
  const [customFrom, setCustomFrom] = useState(() => isoDay(7));
  const [customTo, setCustomTo] = useState(() => isoDay(0));
  const [show, setShow] = useState<Show>("all");
  const [visible, setVisible] = useState(PAGE_SIZE);

  const dateFrom = range === "custom" ? customFrom : isoDay(Number(range));
  const dateTo = range === "custom" ? customTo : isoDay(0);
  const { data, isLoading, isError, refetch } = useCallLog({
    dateFrom,
    dateTo,
    disposition: show === "missed" ? "missed" : undefined,
    did: selectedDid,
  });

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
                setCustomFrom(e.target.value);
                reset();
              }}
            />
            <Field
              label="To"
              type="date"
              value={customTo}
              min={customFrom}
              onChange={(e) => {
                setCustomTo(e.target.value);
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

      {isError ? (
        <Notice
          tone="danger"
          title="We couldn't load the calls."
          action={<Button onClick={() => void refetch()}>Try again</Button>}
        >
          Your call history is safe. This is about the app, not the phone.
        </Notice>
      ) : isLoading ? (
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
