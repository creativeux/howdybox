import { useState } from "react";
import { useAuth } from "../hooks/useAuth";
import { useEditionContext } from "../hooks/useEditionContext";
import {
  useAcceptInvitation,
  useCancelInvitation,
  useDeclineInvitation,
  useIncomingInvitations,
  useInviteMember,
  useInvitations,
  useMembers,
} from "../hooks/useAccount";
import type {
  IncomingInvitation,
  Invitation,
  Member,
} from "../hooks/useAccount";

// --- Sub-components ---

function MemberAvatar({ name, url }: { name: string; url: string }) {
  if (url) {
    return (
      <img
        src={url}
        alt={name}
        className="h-9 w-9 rounded-full object-cover ring-2 ring-[#e0d8ca]"
      />
    );
  }
  const initials = name
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
  return (
    <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#2c2316] text-[10px] font-bold tracking-wider text-[#f0ece4] ring-2 ring-[#e0d8ca]">
      {initials}
    </div>
  );
}

function MemberRow({ member, isYou }: { member: Member; isYou: boolean }) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-[#e0d8ca]/60 bg-[#fdfcf9] px-4 py-3">
      <MemberAvatar name={member.name} url={member.avatar_url} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold text-[#2c2316]">
          {member.name}
          {isYou && (
            <span className="ml-1.5 text-[10px] font-medium uppercase tracking-wider text-[#b0a494]">
              you
            </span>
          )}
        </p>
        <p className="truncate text-xs text-[#b0a494]">{member.email}</p>
      </div>
    </div>
  );
}

function InvitationRow({
  invitation,
  onCancel,
  cancelling,
}: {
  invitation: Invitation;
  onCancel: () => void;
  cancelling: boolean;
}) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-dashed border-[#e0d8ca] bg-[#faf7f2]/60 px-4 py-3">
      <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#f0ece4] text-[#b0a494]">
        <svg
          className="h-4 w-4"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={1.8}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M21.75 6.75v10.5a2.25 2.25 0 01-2.25 2.25h-15a2.25 2.25 0 01-2.25-2.25V6.75m19.5 0A2.25 2.25 0 0019.5 4.5h-15a2.25 2.25 0 00-2.25 2.25m19.5 0v.243a2.25 2.25 0 01-1.07 1.916l-7.5 4.615a2.25 2.25 0 01-2.36 0L3.32 8.91a2.25 2.25 0 01-1.07-1.916V6.75"
          />
        </svg>
      </div>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-[#2c2316]">
          {invitation.email}
        </p>
        <p className="text-xs text-[#b0a494]">
          <span className="inline-flex items-center gap-1">
            <span className="h-1.5 w-1.5 rounded-full bg-[#c27d0e]" />
            Pending
          </span>
        </p>
      </div>
      <button
        onClick={onCancel}
        disabled={cancelling}
        className="rounded-lg border border-[#e0d8ca] px-2.5 py-1 text-xs font-medium text-[#8c7e6e] transition-colors hover:border-[#b83d2e]/30 hover:text-[#b83d2e] disabled:opacity-50"
      >
        {cancelling ? "Cancelling…" : "Cancel"}
      </button>
    </div>
  );
}

function IncomingInvitationRow({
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
  return (
    <div className="flex items-center gap-3 rounded-xl border-[1.5px] border-[#c27d0e]/30 bg-[#fdfcf9] px-4 py-3">
      <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#c27d0e]/10 text-[#c27d0e]">
        <svg
          className="h-4 w-4"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={1.8}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M18 18.72a9.094 9.094 0 003.741-.479 3 3 0 00-4.682-2.72m.94 3.198l.001.031c0 .225-.012.447-.037.666A11.944 11.944 0 0112 21c-2.17 0-4.207-.576-5.963-1.584A6.062 6.062 0 016 18.719m12 0a5.971 5.971 0 00-.941-3.197m0 0A5.995 5.995 0 0012 12.75a5.995 5.995 0 00-5.058 2.772m0 0a3 3 0 00-4.681 2.72 8.986 8.986 0 003.74.477m.94-3.197a5.971 5.971 0 00-.94 3.197M15 6.75a3 3 0 11-6 0 3 3 0 016 0zm6 3a2.25 2.25 0 11-4.5 0 2.25 2.25 0 014.5 0zm-13.5 0a2.25 2.25 0 11-4.5 0 2.25 2.25 0 014.5 0z"
          />
        </svg>
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-[#2c2316]">
          Join {invitation.account_name}
        </p>
        <p className="text-xs text-[#b0a494]">
          Invited by {invitation.invited_by.name}
        </p>
        {phonesMove && (
          <p className="mt-1 text-xs text-[#8c7e6e]">
            Your {invitation.your_phone_count} phone
            {invitation.your_phone_count > 1 ? "s" : ""} will move from{" "}
            <span className="font-medium">{invitation.your_account_name}</span>{" "}
            to <span className="font-medium">{invitation.account_name}</span>
          </p>
        )}
      </div>
      <div className="flex items-center gap-2">
        <button
          onClick={onAccept}
          disabled={accepting || declining}
          className="rounded-lg bg-[#2c2316] px-3 py-1 text-xs font-medium text-[#f0ece4] transition-all hover:bg-[#3d3226] active:scale-[0.97] disabled:opacity-50"
        >
          {accepting ? "Joining…" : "Accept"}
        </button>
        <button
          onClick={onDecline}
          disabled={accepting || declining}
          className="rounded-lg border border-[#e0d8ca] px-3 py-1 text-xs font-medium text-[#8c7e6e] transition-colors hover:border-[#b83d2e]/30 hover:text-[#b83d2e] disabled:opacity-50"
        >
          {declining ? "Declining…" : "Decline"}
        </button>
      </div>
    </div>
  );
}

function InviteForm() {
  const [email, setEmail] = useState("");
  const { invite, isPending, error, reset } = useInviteMember();

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!email.trim()) return;
    invite(email.trim(), { onSuccess: () => setEmail("") });
  }

  return (
    <form onSubmit={handleSubmit} className="flex items-start gap-2">
      <div className="flex-1">
        <input
          type="email"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            if (error) reset();
          }}
          placeholder="Enter email address"
          className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#faf7f2] px-3 py-2 text-sm text-[#2c2316] placeholder:text-[#c4baa8] transition-colors focus:border-[#c27d0e] focus:outline-none focus:ring-[3px] focus:ring-[#c27d0e]/12"
          required
        />
        {error && (
          <p className="mt-1 text-xs text-[#b83d2e]">{error.message}</p>
        )}
      </div>
      <button
        type="submit"
        disabled={isPending || !email.trim()}
        className="rounded-lg bg-[#2c2316] px-4 py-2 text-sm font-medium text-[#f0ece4] transition-all hover:bg-[#3d3226] active:scale-[0.97] disabled:opacity-50"
      >
        {isPending ? "Sending…" : "Invite"}
      </button>
    </form>
  );
}

// --- Main page ---

export function Family() {
  const { user, refreshUser } = useAuth();
  const members = useMembers();
  const invitations = useInvitations();
  const incoming = useIncomingInvitations();
  const { cancel, isPending: cancelPending } = useCancelInvitation();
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

  const pendingInvitations =
    invitations.data?.filter((i) => i.status === "pending") ?? [];

  return (
    <div className="relative font-sans">
      <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />

      <div className="relative p-8">
        <header className="mb-6">
          <h1 className="text-2xl font-bold tracking-tight text-[#2c2316]">
            Family
          </h1>
          <p className="mt-1 text-sm text-[#8c7e6e]">
            Manage who has access to your household
          </p>
          <div className="mt-3 flex items-center gap-2">
            <div className="h-0.5 w-6 rounded-full bg-[#c27d0e]" />
            <div className="h-px flex-1 bg-[#e0d8ca]" />
          </div>
        </header>

        <div className="mx-auto max-w-2xl space-y-8">
          {/* Incoming invitations */}
          {incoming.data && incoming.data.length > 0 && (
            <section>
              <div className="mb-3 flex items-center gap-2">
                <h2 className="text-sm font-semibold uppercase tracking-wider text-[#8c7e6e]">
                  You've been invited
                </h2>
                <span className="rounded-full bg-[#c27d0e]/10 px-2 py-0.5 text-[10px] font-medium text-[#c27d0e]">
                  {incoming.data.length}
                </span>
              </div>
              {(acceptError || declineError) && (
                <p className="mb-2 text-xs text-[#b83d2e]">
                  {(acceptError || declineError)?.message}
                </p>
              )}
              <div className="space-y-2">
                {incoming.data.map((inv) => (
                  <IncomingInvitationRow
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
              </div>
            </section>
          )}

          {/* Invite */}
          <section>
            <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-[#8c7e6e]">
              Invite a family member
            </h2>
            <div className="rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] p-5">
              <p className="mb-3 text-sm text-[#8c7e6e]">
                They'll get access to your household when they create an account
                with this email. HowdyBox doesn't send an email, so let them
                know yourself.
              </p>
              <InviteForm />
            </div>
          </section>

          {/* Members */}
          <section>
            <div className="mb-3 flex items-center gap-2">
              <h2 className="text-sm font-semibold uppercase tracking-wider text-[#8c7e6e]">
                Members
              </h2>
              {members.data && (
                <span className="rounded-full bg-[#f0ece4] px-2 py-0.5 text-[10px] font-medium text-[#8c7e6e]">
                  {members.data.length}
                </span>
              )}
            </div>

            {members.isLoading && (
              <div className="space-y-2">
                {[1, 2].map((i) => (
                  <div
                    key={i}
                    className="h-16 animate-pulse rounded-xl bg-[#ece6da]/40"
                  />
                ))}
              </div>
            )}

            {members.isError && (
              <p className="text-sm text-[#b83d2e]">Failed to load members</p>
            )}

            {members.data && (
              <div className="space-y-2">
                {[...members.data]
                  .sort((a, b) => {
                    if (a.id === user?.id) return -1;
                    if (b.id === user?.id) return 1;
                    return a.name.localeCompare(b.name);
                  })
                  .map((m) => (
                    <MemberRow
                      key={m.id}
                      member={m}
                      isYou={m.id === user?.id}
                    />
                  ))}
              </div>
            )}
          </section>

          {/* Pending invitations */}
          {pendingInvitations.length > 0 && (
            <section>
              <div className="mb-3 flex items-center gap-2">
                <h2 className="text-sm font-semibold uppercase tracking-wider text-[#8c7e6e]">
                  Pending invitations
                </h2>
                <span className="rounded-full bg-[#c27d0e]/10 px-2 py-0.5 text-[10px] font-medium text-[#c27d0e]">
                  {pendingInvitations.length}
                </span>
              </div>
              <div className="space-y-2">
                {pendingInvitations.map((inv) => (
                  <InvitationRow
                    key={inv.id}
                    invitation={inv}
                    onCancel={() => {
                      setActiveInvitationId(inv.id);
                      cancel(inv.id);
                    }}
                    cancelling={cancelPending && activeInvitationId === inv.id}
                  />
                ))}
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
