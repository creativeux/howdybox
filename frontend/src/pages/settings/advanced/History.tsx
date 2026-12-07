import { Card } from "../../../components/ui/Card";
import { Icon } from "../../../components/ui/Icon";
import { List } from "../../../components/ui/ListRow";
import { Notice } from "../../../components/ui/Notice";
import type { SnapshotSummary } from "../../../types/snapshot";
import { formatDay, formatTime, summaryLine } from "./format";
import { SnapshotStatusBadge } from "./ReportView";

export interface HistoryProps {
  snapshots: SnapshotSummary[] | undefined;
  isLoading: boolean;
  isError: boolean;
  onSelect: (id: string) => void;
}

/** Earlier diagnostics; choosing one opens it. */
export function History({
  snapshots,
  isLoading,
  isError,
  onSelect,
}: HistoryProps) {
  if (isError) {
    return (
      <Notice tone="danger" title="We couldn't load the previous diagnostics.">
        They are still saved. Reload the page to try again.
      </Notice>
    );
  }
  if (isLoading) {
    return (
      <p className="hb-muted" role="status">
        Loading previous diagnostics…
      </p>
    );
  }
  if (!snapshots) return null;
  if (snapshots.length === 0) {
    return (
      <Card>
        <p className="hb-muted">
          No diagnostics yet. The first one you run will be kept here.
        </p>
      </Card>
    );
  }
  return (
    <List>
      {snapshots.map((s) => (
        <button
          key={s.id}
          type="button"
          className="hb-row fa-rowlink w-full text-left"
          onClick={() => onSelect(s.id)}
        >
          <span className="hb-grow">
            <span className="hb-name">
              {formatDay(s.created_at)},{" "}
              <span className="hb-mono">{formatTime(s.created_at)}</span>
            </span>
            <span className="hb-sub">
              {summaryLine(s)} · <span className="hb-mono">{s.did}</span>
              {s.sub_account && (
                <>
                  {" "}
                  · <span className="hb-mono">{s.sub_account}</span>
                </>
              )}
            </span>
          </span>
          {s.status !== "complete" && <SnapshotStatusBadge status={s.status} />}
          <Icon name="chevron-right" />
        </button>
      ))}
    </List>
  );
}
