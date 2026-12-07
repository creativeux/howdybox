import { KeyValueRow, List, ListRow } from "../../../components/ui/ListRow";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { useBalance } from "../../../hooks/useBalance";
import { useEditionContext } from "../../../hooks/useEditionContext";
import { useHealth } from "../../../hooks/useHealth";

function Fact({
  ok,
  good,
  bad,
}: {
  /** `undefined` when it cannot be known. */
  ok: boolean | undefined;
  good: string;
  bad: string;
}) {
  if (ok === undefined) return <StatusBadge>Not known</StatusBadge>;
  return ok ? (
    <StatusBadge tone="success">{good}</StatusBadge>
  ) : (
    <StatusBadge tone="danger">{bad}</StatusBadge>
  );
}

/** The three parts every call depends on, and the carrier balance. */
export function SystemStatus() {
  const health = useHealth();
  // The balance is the whole account's: only a household that owns the
  // carrier account sees it.
  const { isDedicatedTenancy } = useEditionContext();
  const balance = useBalance(isDedicatedTenancy);

  if (health.isLoading) {
    return (
      <p className="hb-muted" role="status">
        Checking the system…
      </p>
    );
  }

  const data = health.data;
  return (
    <List>
      <ListRow
        title="App server"
        subtitle="The HowdyBox program itself"
        trailing={
          <Fact
            ok={health.isError ? false : data && data.status === "ok"}
            good="Running"
            bad="Not answering"
          />
        }
      />
      <ListRow
        title="Database"
        subtitle="Where contacts, hours and call history are kept"
        trailing={
          <Fact
            ok={data && data.database === "connected"}
            good="Answering"
            bad="Not answering"
          />
        }
      />
      <ListRow
        title="Phone carrier"
        subtitle="VoIP.ms, which connects the calls"
        trailing={
          <Fact
            ok={data && data.provider === "reachable"}
            good="Reachable"
            bad="Not reachable"
          />
        }
      />
      {isDedicatedTenancy && !balance.isLoading && (
        <KeyValueRow label="Carrier balance">
          {balance.data ? (
            <span className="hb-mono">${balance.data.current_balance}</span>
          ) : (
            <span className="hb-muted">Not available just now</span>
          )}
        </KeyValueRow>
      )}
    </List>
  );
}
