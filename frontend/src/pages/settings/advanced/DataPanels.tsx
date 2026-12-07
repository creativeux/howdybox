import { Fragment, useId, useState } from "react";
import { Button } from "../../../components/ui/Button";
import { Icon } from "../../../components/ui/Icon";
import { KeyValueRow, List } from "../../../components/ui/ListRow";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import type { SnapshotData } from "../../../types/snapshot";

/** Long lists (call records) open a page at a time. */
const RECORDS_SHOWN = 25;

const PANELS: { key: keyof SnapshotData; title: string; about: string }[] = [
  {
    key: "did_config",
    title: "Number configuration",
    about: "How your phone number (the carrier calls it a DID) is set up",
  },
  {
    key: "dids",
    title: "All numbers",
    about: "Every phone number on the carrier account",
  },
  {
    key: "registration",
    title: "Registration",
    about: "Whether the adapter is signed in to the carrier",
  },
  {
    key: "server_info",
    title: "Server",
    about: "Which carrier server the adapter uses",
  },
  {
    key: "sub_accounts",
    title: "Sub-accounts",
    about: "The sign-ins that adapters use on the carrier account",
  },
  {
    key: "balance",
    title: "Balance",
    about: "Money left on the carrier account",
  },
  {
    key: "cdr_inbound",
    title: "Incoming call records",
    about: "The carrier's own list of calls to this number",
  },
  {
    key: "cdr_all",
    title: "All call records",
    about: "The carrier's own list of calls, in and out",
  },
  {
    key: "caller_id_filters",
    title: "Caller filters",
    about: "Rules that let callers through or turn them away",
  },
  {
    key: "time_conditions",
    title: "Time conditions",
    about: "The hours your phone rings, as the carrier stores them",
  },
  {
    key: "ring_groups",
    title: "Ring groups",
    about: "Sets of phones that ring together",
  },
  {
    key: "ivrs",
    title: "Phone menus",
    about: "Recorded menus that callers choose from (IVRs)",
  },
  {
    key: "forwardings",
    title: "Forwarding",
    about: "Numbers that calls are passed on to",
  },
  {
    key: "voicemails",
    title: "Voicemail",
    about: "The mailboxes and their settings",
  },
  {
    key: "call_huntings",
    title: "Call hunting",
    about: "Lists of phones tried one after another",
  },
  {
    key: "queues",
    title: "Queues",
    about: "Lines where callers wait their turn",
  },
  {
    key: "disas",
    title: "Dial-in access",
    about: "Numbers that give a caller a dial tone (DISAs)",
  },
  {
    key: "sip_uris",
    title: "SIP addresses",
    about: "Internet addresses that calls can be sent to (SIP URIs)",
  },
];

type Facts = Record<string, unknown>;

function isFacts(value: unknown): value is Facts {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function valueText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "None";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

function FactRows({ facts }: { facts: Facts }) {
  return (
    <>
      {Object.entries(facts).map(([label, value]) => (
        <KeyValueRow key={label} label={label}>
          <span className="hb-mono" style={{ overflowWrap: "anywhere" }}>
            {valueText(value)}
          </span>
        </KeyValueRow>
      ))}
    </>
  );
}

function Records({ records }: { records: unknown[] }) {
  const [showAll, setShowAll] = useState(false);
  const shown = showAll ? records : records.slice(0, RECORDS_SHOWN);
  return (
    <>
      {shown.map((record, i) => (
        <Fragment key={i}>
          <KeyValueRow label={`Record ${i + 1} of ${records.length}`}>
            {!isFacts(record) && (
              <span className="hb-mono" style={{ overflowWrap: "anywhere" }}>
                {valueText(record)}
              </span>
            )}
          </KeyValueRow>
          {isFacts(record) && <FactRows facts={record} />}
        </Fragment>
      ))}
      {shown.length < records.length && (
        <div style={{ padding: 12 }}>
          <Button block onClick={() => setShowAll(true)}>
            Show all {records.length} records
          </Button>
        </div>
      )}
    </>
  );
}

function DataPanel({
  title,
  about,
  data,
}: {
  title: string;
  about: string;
  data: unknown;
}) {
  const [open, setOpen] = useState(false);
  const regionId = useId();
  const isEmpty = Array.isArray(data)
    ? data.length === 0
    : isFacts(data) && Object.keys(data).length === 0;

  return (
    <>
      <button
        type="button"
        className="hb-row fa-rowlink w-full text-left"
        aria-expanded={open}
        aria-controls={regionId}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="hb-grow">
          <span className="hb-name">{title}</span>
          <span className="hb-sub">{about}</span>
        </span>
        {isEmpty && <StatusBadge>Empty</StatusBadge>}
        <span
          style={{
            display: "inline-flex",
            transform: open ? "rotate(180deg)" : undefined,
          }}
        >
          <Icon name="chevron-down" />
        </span>
      </button>
      {open && (
        <div
          id={regionId}
          role="group"
          aria-label={title}
          className="border-t border-border bg-surface-sunken"
        >
          {isEmpty ? (
            <p className="fa-small" style={{ padding: "12px 16px" }}>
              The carrier has nothing here.
            </p>
          ) : Array.isArray(data) ? (
            <Records records={data} />
          ) : isFacts(data) ? (
            <FactRows facts={data} />
          ) : (
            <p className="hb-mono" style={{ padding: "12px 16px" }}>
              {valueText(data)}
            </p>
          )}
        </div>
      )}
    </>
  );
}

/** Everything the carrier returned, one closed panel per kind of data. */
export function DataPanels({ data }: { data: SnapshotData }) {
  const panels = PANELS.filter(
    ({ key }) => data[key] !== undefined && data[key] !== null,
  );
  if (panels.length === 0) {
    return <p className="hb-muted">This diagnostic kept no carrier data.</p>;
  }
  return (
    <List>
      {panels.map(({ key, title, about }) => (
        <DataPanel key={key} title={title} about={about} data={data[key]} />
      ))}
    </List>
  );
}
