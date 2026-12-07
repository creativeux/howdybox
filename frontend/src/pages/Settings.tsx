import type { ReactNode } from "react";
import { Page } from "../components/shell/AppShell";
import { List, ListRow } from "../components/ui/ListRow";
import { StatusBadge } from "../components/ui/StatusBadge";
import {
  useIncomingInvitations,
  useInvitations,
  useMembers,
} from "../hooks/useAccount";
import { useAuth } from "../hooks/useAuth";
import { useEditionContext } from "../hooks/useEditionContext";
import { usePhoneHealth } from "../hooks/usePhoneHealth";
import { useSelectedPhone } from "../hooks/useSelectedPhone";
import { formatPhoneNumber, phoneName } from "../utils/phone";
import { needsAttention } from "../utils/phoneHealth";

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

function familySummary(
  members: number | undefined,
  pending: number,
): string | undefined {
  if (members === undefined) return undefined;
  const people = plural(members, "member", "members");
  return pending > 0
    ? `${people}, ${plural(pending, "invitation", "invitations")} pending`
    : people;
}

/** Everything that is not Home, Calls or Controls. */
export function Settings() {
  const { user } = useAuth();
  const { isDedicatedTenancy } = useEditionContext();
  const { dids, selectedDid, isLoading: phonesLoading } = useSelectedPhone();
  const { health } = usePhoneHealth();
  const members = useMembers();
  const invitations = useInvitations();
  const incoming = useIncomingInvitations();

  const phone = dids.find((d) => d.did === selectedDid);
  const phoneSummary: ReactNode = phone ? (
    <>
      {phone.friendly_name || phone.description ? `${phoneName(phone)}, ` : ""}
      <span className="hb-mono">{formatPhoneNumber(phone.did)}</span>
    </>
  ) : phonesLoading ? undefined : (
    "No phone set up yet"
  );

  const pending =
    invitations.data?.filter((i) => i.status === "pending").length ?? 0;
  const invitedCount = incoming.data?.length ?? 0;
  const attention = needsAttention(health);

  return (
    <Page narrow>
      <h1 className="fa-h1">Settings</h1>
      <List>
        <ListRow
          to="/settings/phone"
          title="Your phone"
          subtitle={phoneSummary}
        />
        <ListRow
          to="/settings/family"
          title="Family"
          subtitle={familySummary(members.data?.length, pending)}
          trailing={
            invitedCount > 0 && (
              <StatusBadge tone="info">
                {invitedCount === 1 ? "Invitation" : "Invitations"}
              </StatusBadge>
            )
          }
        />
        <ListRow
          to="/settings/account"
          title="Your account"
          subtitle={user ? `${user.name}, ${user.email}` : undefined}
        />
        <ListRow
          to="/settings/service"
          title="Phone service"
          subtitle={
            isDedicatedTenancy ? "Your own carrier account" : "Provided for you"
          }
        />
        <ListRow
          to="/settings/help"
          title="Help and troubleshooting"
          subtitle={
            health.tone === "success" ? "Everything looks fine" : health.title
          }
          trailing={
            attention && (
              <StatusBadge
                tone={health.tone === "danger" ? "danger" : "warning"}
              >
                Needs attention
              </StatusBadge>
            )
          }
        />
      </List>
    </Page>
  );
}
