import { useEffect } from "react";
import {
  ButtonLink,
  Icon,
  IconDisc,
  KeyValueRow,
  List,
  SectionLabel,
  StatusBadge,
} from "../../components/ui";
import { Link } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth";
import { useEditionContext } from "../../hooks/useEditionContext";
import { formatPhoneNumber } from "../../utils/phone";
import type { WizardCompleteResponse } from "../../types/wizard";

export function CompletionStep({ result }: { result: WizardCompleteResponse }) {
  // The carrier's server is only meaningful to a household that holds its
  // own carrier account; elsewhere the carrier is not the household's concern.
  const { isDedicatedTenancy, lineCredentialsManaged } = useEditionContext();
  // Setup has just finished, so what was known about the household at sign-in
  // ("no phone yet") is out of date. Without this, Home would still offer
  // setup until the page was reloaded.
  const { refreshUser } = useAuth();
  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);
  return (
    <>
      <div className="fa-celebrate">
        <span style={{ display: "inline-flex" }}>
          <IconDisc>
            <Icon name="check" size={28} />
          </IconDisc>
        </span>
        <h1 className="fa-h1-lg" style={{ margin: "12px 0 8px" }}>
          Your phone is ready
        </h1>
        <p className="fa-lead">
          Setup is complete. Pick up the phone and make a call.
        </p>
      </div>

      <SectionLabel>Your phone</SectionLabel>
      <List>
        <KeyValueRow label="Phone number">
          <span className="hb-mono">{formatPhoneNumber(result.did)}</span>
        </KeyValueRow>
        {result.friendly_name && (
          <KeyValueRow label="Name">{result.friendly_name}</KeyValueRow>
        )}
        {isDedicatedTenancy && result.pop_server && (
          <KeyValueRow label="Carrier server">
            <span className="hb-mono">{result.pop_server}</span>
          </KeyValueRow>
        )}
        <KeyValueRow
          label={lineCredentialsManaged ? "Service address" : "911 address"}
        >
          {result.e911_configured ? (
            <StatusBadge tone="success">Set up</StatusBadge>
          ) : (
            <StatusBadge tone="danger">Not set up</StatusBadge>
          )}
        </KeyValueRow>
      </List>

      <ButtonLink to="/" variant="primary" block>
        Go to Home
      </ButtonLink>
      <Link
        to="/controls"
        className="fa-textlink"
        style={{ alignSelf: "center" }}
      >
        Choose who can call and when
      </Link>
    </>
  );
}
