import type { ComponentType } from "react";
import { Link } from "react-router-dom";
import { Page } from "../../components/shell/AppShell";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, SectionLabel } from "../../components/ui/Card";
import { CheckLine, CheckStep } from "../../components/ui/CheckLine";
import { HealthLine } from "../../components/ui/HealthLine";
import { Icon } from "../../components/ui/Icon";
import { IconDisc, List, ListRow } from "../../components/ui/ListRow";
import { useEditionContext } from "../../hooks/useEditionContext";
import { useHasPhone } from "../../hooks/useHasPhone";
import {
  usePhoneHealth,
  type PhoneHealthResult,
} from "../../hooks/usePhoneHealth";
import { ringSentence } from "../../utils/schedule";

export interface HelpProps {
  /** Shown under "More" in place of the default card when the service is provided. */
  supportPanel?: ComponentType;
}

/** "4:31 PM" in the phone's timezone (the browser's if the zone is unknown). */
function clockTime(iso: string, timezone: string | undefined): string | null {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  const options: Intl.DateTimeFormatOptions = {
    hour: "numeric",
    minute: "2-digit",
  };
  try {
    return new Intl.DateTimeFormat("en-US", {
      ...options,
      timeZone: timezone,
    }).format(date);
  } catch {
    return new Intl.DateTimeFormat("en-US", options).format(date);
  }
}

function AdapterCheck({
  connected,
  isChecking,
  recheck,
}: Pick<PhoneHealthResult, "connected" | "isChecking" | "recheck">) {
  if (connected === true) {
    return <CheckLine title="The adapter is connected." />;
  }
  if (connected === false) {
    return (
      <CheckLine
        tone="danger"
        title="The adapter isn't connected."
        detail="Calls won't ring and the phone can't dial out, including 911."
      >
        <CheckStep>
          <b>Try this:</b> check that the adapter is plugged into your router
          and its light is on.
        </CheckStep>
        <Button variant="primary" block onClick={recheck} disabled={isChecking}>
          {isChecking ? "Checking…" : "Check again"}
        </Button>
      </CheckLine>
    );
  }
  return (
    <CheckLine
      tone="neutral"
      title={
        isChecking
          ? "Checking whether the adapter is connected…"
          : "We can't tell yet if the adapter is connected."
      }
    >
      {!isChecking && <Button onClick={recheck}>Check again</Button>}
    </CheckLine>
  );
}

function CallsCheck({
  connected,
  callsUnreachable,
}: Pick<PhoneHealthResult, "connected" | "callsUnreachable">) {
  if (connected !== true) {
    return (
      <CheckLine
        tone="neutral"
        title="We can't tell yet if calls are reaching the phone."
        detail="This needs the adapter to be connected first."
      />
    );
  }
  if (callsUnreachable === null) {
    return (
      <CheckLine
        tone="neutral"
        title="We can't tell yet if calls are reaching the phone."
      />
    );
  }
  if (callsUnreachable) {
    return (
      <CheckLine
        tone="danger"
        title="Calls aren't getting through to the phone."
        detail="The phone can still call out, including 911."
      />
    );
  }
  return <CheckLine title="Calls are reaching the phone." />;
}

function RingCheck({ ring }: Pick<PhoneHealthResult, "ring">) {
  if (ring.kind === "unknown") {
    return (
      <CheckLine
        tone="neutral"
        title="We can't tell yet if the phone can ring right now."
        detail="We couldn't load your hours just now."
      />
    );
  }
  if (ring.kind === "quiet") {
    return (
      <CheckLine
        tone="info"
        title="The phone is quiet right now."
        detail={`It's outside your set hours. ${ringSentence(ring)}.`}
      />
    );
  }
  return (
    <CheckLine
      title="The phone can ring right now."
      detail={
        ring.kind === "always"
          ? "No hours are set, so it rings at any hour."
          : `It's inside your set hours. ${ringSentence(ring)}.`
      }
    />
  );
}

/** Plain-words checks on the phone, and where to go when they are not enough. */
export function Help({ supportPanel: SupportPanel }: HelpProps) {
  const {
    isDedicatedTenancy,
    lineCredentialsManaged,
    isLoading: isLoadingEdition,
  } = useEditionContext();
  const hasPhone = useHasPhone();
  const {
    health,
    ring,
    controls,
    connected,
    callsUnreachable,
    checkedAt,
    isChecking,
    recheck,
  } = usePhoneHealth({ live: true });

  const checkedTime = checkedAt
    ? clockTime(checkedAt, controls?.timezone)
    : null;
  const serverDown = health.kind === "server_unreachable";

  return (
    <Page narrow>
      <Link className="fa-back" to="/settings">
        <Icon name="chevron-right" size={16} />
        Settings
      </Link>
      <h1 className="fa-h1">Help and troubleshooting</h1>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 12,
          flexWrap: "wrap",
        }}
      >
        <h2 className="hb-label">Check my phone</h2>
        {checkedTime && !serverDown && hasPhone !== false && (
          <span className="fa-small" style={{ marginLeft: "auto" }}>
            Checked at <span className="hb-mono">{checkedTime}</span>
          </span>
        )}
      </div>
      {serverDown ? (
        <HealthLine
          tone={health.tone}
          title={health.title}
          detail={health.detail}
          action={
            <Button variant="primary" block onClick={recheck}>
              Try again
            </Button>
          }
        />
      ) : hasPhone === false ? (
        <Card style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <p className="hb-muted">
            There is no phone to check yet. Checks appear here once a phone is
            set up.
          </p>
          <ButtonLink to="/setup" block>
            Set up a phone
          </ButtonLink>
        </Card>
      ) : (
        <List>
          <AdapterCheck
            connected={connected}
            isChecking={isChecking}
            recheck={recheck}
          />
          <CallsCheck
            connected={connected}
            callsUnreachable={callsUnreachable}
          />
          <RingCheck ring={ring} />
        </List>
      )}
      <SectionLabel>More</SectionLabel>
      {isLoadingEdition ? null : isDedicatedTenancy &&
        !lineCredentialsManaged ? (
        <>
          <List>
            <ListRow
              to="/settings/help/advanced"
              leading={
                <IconDisc>
                  <Icon name="line-health" />
                </IconDisc>
              }
              title="Advanced"
              subtitle="Full diagnostics, adapter settings, set up again"
            />
          </List>
          <p className="fa-small">
            You run this HowdyBox yourself, so the fixes are yours to make.
            Advanced shows everything we know.
          </p>
        </>
      ) : SupportPanel ? (
        <SupportPanel />
      ) : (
        <Card>
          <p>Need a hand? Contact the people who set up your HowdyBox.</p>
        </Card>
      )}
    </Page>
  );
}
