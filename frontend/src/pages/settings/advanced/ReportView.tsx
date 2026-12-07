import { SectionLabel } from "../../../components/ui/Card";
import { KeyValueRow, List } from "../../../components/ui/ListRow";
import { Notice } from "../../../components/ui/Notice";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import type { SnapshotReport, SnapshotStatus } from "../../../types/snapshot";
import { DataPanels } from "./DataPanels";
import { Findings } from "./Findings";
import { findingCount, formatDay, formatTime } from "./format";

export function SnapshotStatusBadge({ status }: { status: SnapshotStatus }) {
  if (status === "complete") {
    return <StatusBadge tone="success">Complete</StatusBadge>;
  }
  if (status === "failed") {
    return <StatusBadge tone="danger">Failed</StatusBadge>;
  }
  return <StatusBadge tone="warning">Not finished</StatusBadge>;
}

/** One diagnostic: what it looked at, what it found, and the data behind it. */
export function ReportView({ report }: { report: SnapshotReport }) {
  const errors = Object.entries(report.collection_errors);

  return (
    <>
      <section className="fa-stack">
        <SectionLabel>
          Diagnostic from {formatDay(report.created_at)},{" "}
          {formatTime(report.created_at)}
        </SectionLabel>
        <List>
          <KeyValueRow
            label="Result"
            trailing={<SnapshotStatusBadge status={report.status} />}
          >
            {report.anomalies.length === 0
              ? "No findings"
              : findingCount(report.anomalies.length)}
          </KeyValueRow>
          <KeyValueRow label="Phone number (the carrier calls it a DID)">
            <span className="hb-mono">{report.did || "Not known"}</span>
          </KeyValueRow>
          <KeyValueRow label="Sub-account (the sign-in the adapter uses)">
            <span className="hb-mono">{report.sub_account}</span>
          </KeyValueRow>
        </List>
      </section>

      <section className="fa-stack">
        <SectionLabel>Findings</SectionLabel>
        {report.anomalies.length === 0 ? (
          <Notice tone="success" title="All checks passed">
            Nothing unusual in how the carrier account is set up.
          </Notice>
        ) : (
          <Findings report={report} />
        )}
      </section>

      {errors.length > 0 && (
        <section className="fa-stack">
          <SectionLabel>What could not be read</SectionLabel>
          <p className="fa-small">
            The carrier did not answer for these parts, so the findings may be
            incomplete. Run the diagnostic again in a few minutes.
          </p>
          <List>
            {errors.map(([key, message]) => (
              <KeyValueRow key={key} label={key}>
                <span style={{ overflowWrap: "anywhere" }}>{message}</span>
              </KeyValueRow>
            ))}
          </List>
        </section>
      )}

      <section className="fa-stack">
        <SectionLabel>The data behind the findings</SectionLabel>
        <DataPanels data={report.snapshot_data} />
      </section>
    </>
  );
}
