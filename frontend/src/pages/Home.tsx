import type { ComponentType } from "react";
import { Link } from "react-router-dom";
import { CallRow } from "../components/CallRow";
import { SetupPrompt } from "../components/SetupPrompt";
import { Page } from "../components/shell/AppShell";
import { Button, ButtonLink } from "../components/ui/Button";
import { Card, SectionLabel } from "../components/ui/Card";
import { HealthLine } from "../components/ui/HealthLine";
import { Icon } from "../components/ui/Icon";
import type { IconName } from "../components/ui/icons";
import { IconDisc, List, ListRow } from "../components/ui/ListRow";
import { Notice } from "../components/ui/Notice";
import { PhoneNumber } from "../components/ui/PhoneNumber";
import { useCallLog } from "../hooks/useCallLog";
import { useHasPhone } from "../hooks/useHasPhone";
import { useFirstRing } from "../hooks/useFirstRing";
import { usePhoneHealth } from "../hooks/usePhoneHealth";
import { useSelectedPhone } from "../hooks/useSelectedPhone";
import { callWhen, callWhenPhrase, callerDisplay } from "../utils/calls";
import { formatPhoneNumber, phoneName } from "../utils/phone";
import type { PhoneHealth } from "../utils/phoneHealth";
import { whoCanCall } from "../utils/rules";
import { ringSentence, todayHours, type RingStatus } from "../utils/schedule";

const RECENT_CALLS = 5;

function ringLine(
  health: PhoneHealth,
  ring: RingStatus,
): { icon: IconName; text: string } {
  if (health.kind === "not_connected") {
    return {
      icon: "blocked",
      text: "Not ringing until the phone is connected",
    };
  }
  if (ring.kind === "unknown") {
    return { icon: "schedule", text: ringSentence(ring) };
  }
  return {
    icon: ring.kind === "quiet" ? "schedule" : "bell",
    text: ringSentence(ring),
  };
}

function RecentCalls({
  did,
  timezone,
  ready,
}: {
  did: string;
  timezone?: string;
  /** The phone's timezone is known (or known to be unset). */
  ready: boolean;
}) {
  // The zone makes "the last week" days where the phone is. Waiting for it
  // keeps this to one request.
  const log = useCallLog({ did, timezone }, ready);
  const { data, isError } = log;
  const isLoading = log.isLoading || !ready;
  const calls = data?.calls.slice(0, RECENT_CALLS) ?? [];
  return (
    <section className="fa-stack fa-home-calls">
      <SectionLabel>Recent calls</SectionLabel>
      {isError ? (
        <Card>
          <p className="hb-muted">We couldn&apos;t load the calls just now.</p>
        </Card>
      ) : isLoading ? (
        <Card>
          <p className="hb-muted">Loading calls…</p>
        </Card>
      ) : calls.length === 0 ? (
        <Card>
          <p className="hb-muted">
            No calls yet. The bells are ready when they are.
          </p>
        </Card>
      ) : (
        <List>
          {calls.map((call) => (
            <CallRow
              key={call.id}
              call={call}
              when={callWhen(call.date, timezone)}
            />
          ))}
        </List>
      )}
      <Link className="fa-textlink" to="/calls">
        See all calls
      </Link>
    </section>
  );
}

/** Marks the phone's first answered call, once. */
function FirstRing({
  did,
  activatedAt,
  timezone,
}: {
  did: string;
  activatedAt: string | null | undefined;
  timezone?: string;
}) {
  const { call, dismiss } = useFirstRing(did, activatedAt);
  if (!call) return null;
  const who = callerDisplay(call) ?? formatPhoneNumber(call.phone_number);
  return (
    <Card>
      <div className="fa-line" style={{ alignItems: "flex-start" }}>
        <IconDisc>
          <Icon name="bell" />
        </IconDisc>
        <div style={{ flex: 1, minWidth: 0 }}>
          <h2 className="fa-h2">The phone rang, and someone picked up.</h2>
          <p className="hb-muted" style={{ marginTop: 4 }}>
            {who} called {callWhenPhrase(call.date, timezone)}. That was this
            phone&apos;s first call.
          </p>
        </div>
      </div>
      <div style={{ marginTop: 12 }}>
        <Button block onClick={dismiss}>
          Got it
        </Button>
      </div>
    </Card>
  );
}

/** Whether the phone works, the phone itself, and what it has been up to. */
export function Home({
  setupPrompt: Prompt = SetupPrompt,
}: {
  /** Shown instead of core's prompt while there is no phone. */
  setupPrompt?: ComponentType;
} = {}) {
  const hasPhone = useHasPhone();
  const { dids, selectedDid } = useSelectedPhone();
  // Home is where the phone's state is read, so it keeps checking.
  const { health, ring, controls, rules, recheck } = usePhoneHealth({
    live: true,
  });

  if (hasPhone === false) {
    return (
      <Page narrow>
        {health.kind === "server_unreachable" && (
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
        )}
        <Prompt />
      </Page>
    );
  }

  const phone = dids.find((d) => d.did === selectedDid);
  const line = ringLine(health, ring);
  const hoursOn = controls?.enabled ? controls.schedules : [];

  return (
    <Page>
      <HealthLine
        tone={health.tone}
        title={health.title}
        detail={health.detail}
        action={
          health.action &&
          (health.action.to ? (
            <ButtonLink to={health.action.to} variant="primary" block>
              {health.action.label}
            </ButtonLink>
          ) : (
            <Button variant="primary" block onClick={recheck}>
              {health.action.label}
            </Button>
          ))
        }
      />
      {phone && (
        <FirstRing
          key={phone.did}
          did={phone.did}
          activatedAt={phone.activated_at}
          timezone={controls?.timezone}
        />
      )}
      {phone && (
        <div className="fa-home">
          <Card className="fa-home-phone">
            <h1 className="fa-h1">{phoneName(phone)}</h1>
            <div style={{ marginTop: 4 }}>
              <PhoneNumber value={phone.did} copyable />
            </div>
            <p className="fa-line" style={{ marginTop: 8 }}>
              <Icon name={line.icon} />
              <span>{line.text}</span>
            </p>
          </Card>
          <RecentCalls
            did={phone.did}
            timezone={controls?.timezone || undefined}
            ready={rules !== "loading"}
          />
          <section className="fa-stack fa-home-rules">
            <SectionLabel>Your rules</SectionLabel>
            {rules === "failed" ? (
              <Notice
                title="We couldn't load your rules just now."
                action={<Button onClick={recheck}>Try again</Button>}
              >
                They are still in place on the phone.
              </Notice>
            ) : (
              <List>
                <ListRow
                  to="/controls"
                  leading={
                    <IconDisc>
                      <Icon name="contact" />
                    </IconDisc>
                  }
                  title="Who can call"
                  subtitle={
                    rules === "loading" ? "Checking…" : whoCanCall(controls)
                  }
                />
                <ListRow
                  to="/controls"
                  leading={
                    <IconDisc>
                      <Icon name="schedule" />
                    </IconDisc>
                  }
                  title="When it rings"
                  subtitle={
                    rules === "loading"
                      ? "Checking…"
                      : todayHours(hoursOn, controls?.timezone)
                  }
                />
              </List>
            )}
          </section>
        </div>
      )}
    </Page>
  );
}
