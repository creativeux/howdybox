import type { ComponentType } from "react";
import { Link } from "react-router-dom";
import { Page } from "../../components/shell/AppShell";
import { Card } from "../../components/ui/Card";
import { HealthLine } from "../../components/ui/HealthLine";
import { Icon } from "../../components/ui/Icon";
import { KeyValueRow, List } from "../../components/ui/ListRow";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { useBalance } from "../../hooks/useBalance";
import { useEditionContext } from "../../hooks/useEditionContext";
import { useHealth } from "../../hooks/useHealth";
import { LOW_BALANCE } from "../../utils/phoneHealth";

export interface PhoneServiceProps {
  /** Shown in place of the default card when the service is provided. */
  servicePanel?: ComponentType;
}

/** "$4.12" from the API's string of dollars; the string itself if it isn't a number. */
function money(dollars: string): string {
  const amount = Number(dollars);
  if (dollars.trim() === "" || Number.isNaN(amount)) return dollars;
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(amount);
}

function CarrierAccount() {
  const server = useHealth();
  const balance = useBalance(true);

  const current = balance.data?.current_balance;
  const amount = current === undefined ? NaN : Number(current);
  const isEmpty = amount <= 0;
  const isLow = !isEmpty && (balance.data?.is_low ?? amount < LOW_BALANCE);

  return (
    <>
      {isEmpty && (
        <HealthLine
          tone="danger"
          title="Your phone carrier balance has run out."
          detail="Calls stop working until you add funds on the VoIP.ms website."
        />
      )}
      {isLow && (
        <HealthLine
          tone="warning"
          title="Your phone carrier balance is running low."
          detail="Calls work for now. They stop when the balance reaches zero. Add funds on the VoIP.ms website."
        />
      )}
      <List>
        <KeyValueRow
          label="Phone carrier"
          trailing={
            server.data ? (
              server.data.provider === "reachable" ? (
                <StatusBadge tone="success">Connected</StatusBadge>
              ) : (
                <StatusBadge tone="external">Can&apos;t be reached</StatusBadge>
              )
            ) : (
              server.isLoading && <StatusBadge>Checking</StatusBadge>
            )
          }
        >
          <b>VoIP.ms</b>
        </KeyValueRow>
        <KeyValueRow
          label="Balance"
          trailing={
            isEmpty ? (
              <StatusBadge tone="danger">Empty</StatusBadge>
            ) : (
              isLow && <StatusBadge tone="warning">Low</StatusBadge>
            )
          }
        >
          {current !== undefined ? (
            <span
              className="hb-mono"
              style={{ fontSize: 22, lineHeight: "28px", fontWeight: 500 }}
            >
              {money(current)}
            </span>
          ) : balance.isError ? (
            <span className="hb-muted">
              We couldn&apos;t load the balance just now.
            </span>
          ) : (
            <span className="hb-muted">Loading…</span>
          )}
        </KeyValueRow>
      </List>
      <p className="fa-small">
        This is the only place your carrier balance is shown.
      </p>
    </>
  );
}

/** Who provides the phone service and, for your own carrier account, how it stands. */
export function PhoneService({
  servicePanel: ServicePanel,
}: PhoneServiceProps) {
  const { isDedicatedTenancy } = useEditionContext();
  return (
    <Page narrow>
      <Link className="fa-back" to="/settings">
        <Icon name="chevron-right" size={16} />
        Settings
      </Link>
      <h1 className="fa-h1">Phone service</h1>
      {isDedicatedTenancy ? (
        <CarrierAccount />
      ) : ServicePanel ? (
        <ServicePanel />
      ) : (
        <Card>
          <p>
            Your phone service is provided for you. There is nothing to manage
            here.
          </p>
        </Card>
      )}
    </Page>
  );
}
