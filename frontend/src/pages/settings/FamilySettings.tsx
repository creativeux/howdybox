import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Page } from "../../components/shell/AppShell";
import { Avatar } from "../../components/ui/Avatar";
import { Button } from "../../components/ui/Button";
import { Card, SectionLabel } from "../../components/ui/Card";
import { ConfirmDialog } from "../../components/ui/ConfirmDialog";
import { CopyButton } from "../../components/ui/CopyButton";
import { Field } from "../../components/ui/Field";
import { Icon } from "../../components/ui/Icon";
import { List, ListRow } from "../../components/ui/ListRow";
import { Notice } from "../../components/ui/Notice";
import {
  useAcceptInvitation,
  useCancelInvitation,
  useDeclineInvitation,
  useIncomingInvitations,
  useInviteMember,
  useInvitations,
  useMakeResetLink,
  useMembers,
  type IncomingInvitation,
  type Member,
} from "../../hooks/useAccount";
import { useAuth } from "../../hooks/useAuth";
import { useEditionContext } from "../../hooks/useEditionContext";

/** "Dec 3" from an ISO date; nothing if it can't be read. */
function shortDate(iso: string): string | null {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
  }).format(date);
}

const PROVIDER_NAMES: Record<string, string> = {
  google: "Google",
  facebook: "Facebook",
};

/** "signs in with Google" for a member with no password; nothing otherwise. */
function providerOnlyNote(member: Member): string | null {
  const methods = member.sign_in_methods ?? [];
  if (methods.length === 0 || methods.includes("password")) return null;
  const names = methods.map((m) => PROVIDER_NAMES[m] ?? m);
  return `signs in with ${names.join(" or ")}`;
}

/** "Dec 8, 4:30 PM" from an ISO date; nothing if it can't be read. */
function dateTime(iso: string): string | null {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

/** A reset link just made: shown once, with a copy button. */
function ResetLinkCard({
  name,
  url,
  expiresAt,
  onDone,
}: {
  name: string;
  url: string;
  expiresAt: string;
  onDone: () => void;
}) {
  const until = dateTime(expiresAt);
  return (
    <Card style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <p>
        <b>Password reset link for {name}</b>
      </p>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <code
          className="hb-mono hb-grow"
          style={{ wordBreak: "break-all", userSelect: "all" }}
        >
          {url}
        </code>
        <CopyButton value={url} label={`Copy the reset link for ${name}`} />
      </div>
      <p className="hb-muted">
        Send it to {name} yourself; HowdyBox doesn&apos;t. It works once, for 24
        hours{until ? ` (until ${until})` : ""}. Anyone with the link can set{" "}
        {name}&apos;s password, so send it only to them. You won&apos;t see it
        again.
      </p>
      <div>
        <Button onClick={onDone}>Done</Button>
      </div>
    </Card>
  );
}

function IncomingInvitationCard({
  invitation,
  onAccept,
  onDecline,
  accepting,
  declining,
}: {
  invitation: IncomingInvitation;
  onAccept: () => void;
  onDecline: () => void;
  accepting: boolean;
  declining: boolean;
}) {
  const { edition } = useEditionContext();
  // Under shared tenancy a sole member's household never moves (the accept
  // is refused with a 409), so the "will move" line would be wrong. Decided
  // on the served tenancy, not `isDedicatedTenancy`, which is also false
  // while the edition loads: self-hosters always see the line.
  const phonesMove =
    invitation.your_phone_count > 0 && edition.provider_tenancy !== "shared";
  const busy = accepting || declining;
  return (
    <Card style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <p>
        <b>
          {invitation.invited_by.name} invited you to join{" "}
          {invitation.account_name}.
        </b>
        {phonesMove && (
          <span className="hb-muted" style={{ display: "block" }}>
            Your {invitation.your_phone_count}{" "}
            {invitation.your_phone_count > 1 ? "phones" : "phone"} will move
            from {invitation.your_account_name} to {invitation.account_name}.
          </span>
        )}
      </p>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <Button
          onClick={onDecline}
          disabled={busy}
          aria-label={`Decline the invitation to ${invitation.account_name}`}
        >
          {declining ? "Declining…" : "Decline"}
        </Button>
        <Button
          onClick={onAccept}
          disabled={busy}
          aria-label={`Accept the invitation to ${invitation.account_name}`}
        >
          {accepting ? "Joining…" : "Accept"}
        </Button>
      </div>
    </Card>
  );
}

function InviteForm() {
  const [email, setEmail] = useState("");
  const { invite, isPending, error, reset } = useInviteMember();

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!email.trim()) return;
    invite(email.trim(), { onSuccess: () => setEmail("") });
  }

  return (
    <Card>
      <form
        onSubmit={handleSubmit}
        style={{ display: "flex", flexDirection: "column", gap: 12 }}
      >
        <Field
          label="Email"
          type="email"
          placeholder="name@example.com"
          autoComplete="off"
          required
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            if (error) reset();
          }}
          error={error?.message}
          help="They get access to your household when they create an account with this email, and can see calls and change the rules, the same as you. HowdyBox doesn't send an email, so let them know yourself."
        />
        <Button
          type="submit"
          variant="primary"
          block
          disabled={isPending || !email.trim()}
        >
          {isPending ? "Sending…" : "Send invitation"}
        </Button>
      </form>
    </Card>
  );
}

/** Who shares the household: members, invitations sent and received. */
export function FamilySettings() {
  const { user, refreshUser } = useAuth();
  const members = useMembers();
  const invitations = useInvitations();
  const incoming = useIncomingInvitations();
  const {
    cancel,
    isPending: cancelPending,
    error: cancelError,
  } = useCancelInvitation();
  const {
    accept,
    isPending: acceptPending,
    error: acceptError,
  } = useAcceptInvitation();
  const {
    decline,
    isPending: declinePending,
    error: declineError,
  } = useDeclineInvitation();
  const [activeInvitationId, setActiveInvitationId] = useState<string | null>(
    null,
  );
  const resetLink = useMakeResetLink();
  // The member a reset link is being made for (the dialog is open).
  const [resetFor, setResetFor] = useState<Member | null>(null);
  const [ownPassword, setOwnPassword] = useState("");
  const iHavePassword = (user?.sign_in_methods ?? []).includes("password");
  const linkFor = (members.data ?? []).find(
    (m) => m.id === resetLink.variables?.userId,
  );

  function closeResetDialog() {
    setResetFor(null);
    setOwnPassword("");
    resetLink.reset();
  }

  function submitResetLink() {
    if (!resetFor || !ownPassword || resetLink.isPending) return;
    resetLink.makeLink(
      { userId: resetFor.id, password: ownPassword },
      {
        onSuccess: () => {
          setResetFor(null);
          setOwnPassword("");
        },
      },
    );
  }

  const pendingInvitations =
    invitations.data?.filter((i) => i.status === "pending") ?? [];
  const answerError = acceptError || declineError;
  const sortedMembers = [...(members.data ?? [])].sort((a, b) => {
    if (a.id === user?.id) return -1;
    if (b.id === user?.id) return 1;
    return a.name.localeCompare(b.name);
  });

  return (
    <Page narrow>
      <Link className="fa-back" to="/settings">
        <Icon name="chevron-right" size={16} />
        Settings
      </Link>
      <h1 className="fa-h1">Family</h1>

      {incoming.data && incoming.data.length > 0 && (
        <>
          <SectionLabel>Invitations for you</SectionLabel>
          {answerError && <Notice tone="danger">{answerError.message}</Notice>}
          {incoming.data.map((inv) => (
            <IncomingInvitationCard
              key={inv.id}
              invitation={inv}
              onAccept={() => {
                setActiveInvitationId(inv.id);
                accept(inv.id)
                  .then(refreshUser)
                  .catch(() => {});
              }}
              onDecline={() => {
                setActiveInvitationId(inv.id);
                decline(inv.id);
              }}
              accepting={acceptPending && activeInvitationId === inv.id}
              declining={declinePending && activeInvitationId === inv.id}
            />
          ))}
        </>
      )}

      <SectionLabel>
        Members{members.data ? ` (${members.data.length})` : ""}
      </SectionLabel>
      {members.isLoading && (
        <Card>
          <p className="hb-muted">Loading members…</p>
        </Card>
      )}
      {members.isError && (
        <Notice tone="danger">
          We couldn&apos;t load the members. Try again in a moment.
        </Notice>
      )}
      {members.data && (
        <List>
          {sortedMembers.map((m) => {
            const isYou = m.id === user?.id;
            const providerOnly = providerOnlyNote(m);
            const canReset =
              iHavePassword &&
              !isYou &&
              (m.sign_in_methods ?? []).includes("password");
            return (
              <ListRow
                key={m.id}
                leading={<Avatar name={m.name} imageUrl={m.avatar_url} />}
                title={m.name}
                subtitle={[m.email, isYou && "you", providerOnly]
                  .filter(Boolean)
                  .join(" · ")}
                trailing={
                  canReset ? (
                    <Button
                      variant="quiet"
                      aria-label={`Make a password reset link for ${m.name || m.email}`}
                      disabled={resetLink.isPending}
                      onClick={() => {
                        resetLink.reset();
                        setOwnPassword("");
                        setResetFor(m);
                      }}
                    >
                      Reset link
                    </Button>
                  ) : undefined
                }
              />
            );
          })}
        </List>
      )}
      {resetFor && (
        <ConfirmDialog
          title={`Make a reset link for ${resetFor.name || resetFor.email}?`}
          confirmLabel={resetLink.isPending ? "Making…" : "Make link"}
          busy={resetLink.isPending}
          onCancel={closeResetDialog}
          onConfirm={submitResetLink}
        >
          <form
            className="fa-stack"
            onSubmit={(e) => {
              e.preventDefault();
              submitResetLink();
            }}
          >
            <p>
              Enter your own password to confirm it&apos;s you. The link lets{" "}
              {resetFor.name || resetFor.email} choose a new password.
            </p>
            <Field
              label="Your password"
              id="current-password"
              name="current-password"
              type="password"
              autoComplete="current-password"
              maxLength={72}
              value={ownPassword}
              onChange={(e) => {
                setOwnPassword(e.target.value);
                if (resetLink.error) resetLink.reset();
              }}
              error={
                resetLink.error
                  ? resetLink.error.message ||
                    "We couldn't make the reset link. Try again."
                  : undefined
              }
              required
            />
          </form>
        </ConfirmDialog>
      )}
      {resetLink.link && (
        <ResetLinkCard
          name={linkFor?.name || linkFor?.email || "them"}
          url={resetLink.link.url}
          expiresAt={resetLink.link.expires_at}
          onDone={resetLink.reset}
        />
      )}
      {members.data && members.data.length > 1 && (
        <p className="hb-muted">
          {iHavePassword
            ? "If someone forgets their password, make them a reset link and they can choose a new one. You'll be asked for your own password first."
            : "Only members who sign in with a password can make reset links. If someone forgets their password, ask one of them."}
        </p>
      )}

      {pendingInvitations.length > 0 && (
        <>
          <SectionLabel>Waiting for an answer</SectionLabel>
          {cancelError && (
            <Notice tone="danger">
              {cancelError.message ||
                "We couldn't cancel the invitation. Try again."}
            </Notice>
          )}
          <List>
            {pendingInvitations.map((inv) => {
              const cancelling = cancelPending && activeInvitationId === inv.id;
              const invited = shortDate(inv.created_at);
              return (
                <ListRow
                  key={inv.id}
                  title={inv.email}
                  subtitle={
                    invited ? (
                      <>
                        Invited <span className="hb-mono">{invited}</span>
                      </>
                    ) : (
                      "Invited"
                    )
                  }
                  trailing={
                    <Button
                      variant="quiet"
                      aria-label={`Cancel the invitation for ${inv.email}`}
                      disabled={cancelling}
                      onClick={() => {
                        setActiveInvitationId(inv.id);
                        cancel(inv.id);
                      }}
                    >
                      {cancelling ? "Cancelling…" : "Cancel"}
                    </Button>
                  }
                />
              );
            })}
          </List>
        </>
      )}

      <SectionLabel>Invite someone</SectionLabel>
      <InviteForm />
    </Page>
  );
}
