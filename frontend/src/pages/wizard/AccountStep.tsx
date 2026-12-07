import { useState, type ComponentType, type FormEvent } from "react";
import {
  Button,
  CopyButton,
  Field,
  KeyValueRow,
  List,
  Notice,
  SectionLabel,
} from "../../components/ui";
import { BYO_CREDENTIALS_STRATEGY } from "../../contexts/edition-context-value";
import { useEditionContext } from "../../hooks/useEditionContext";
import { useWizard } from "../../hooks/useWizard";
import { useWizardAccount } from "../../hooks/useWizardAccount";
import { ExternalProvisioningStep } from "./ExternalProvisioningStep";
import { StepSkeleton } from "./parts";

export interface AccountStepProps {
  /** Rendered instead of ExternalProvisioningStep when the strategy is not
   *  byo_credentials. Default: ExternalProvisioningStep. */
  externalProvisioningStep?: ComponentType;
}

/**
 * The wizard's account-connection step, rendered per the deployment's
 * provisioning strategy: the credentials form for `byo_credentials`, the
 * neutral external-provisioning step (or the consuming app's
 * `externalProvisioningStep`) for any other strategy. The BYO form and the
 * loading placeholder are never replaced.
 */
export function AccountStep({
  externalProvisioningStep: ExternalStep = ExternalProvisioningStep,
}: AccountStepProps = {}) {
  const { edition, isLoading } = useEditionContext();

  if (isLoading) {
    return <StepSkeleton />;
  }
  if (edition.provisioning_strategy !== BYO_CREDENTIALS_STRATEGY) {
    return <ExternalStep />;
  }
  return <ByoCredentialsStep />;
}

/** Bring-your-own VoIP.ms credentials (self-host). */
function ByoCredentialsStep() {
  const { status, markStepComplete } = useWizard();
  const {
    serverIp,
    connectAccount,
    isConnecting,
    connectionResult,
    connectionError,
    resetConnection,
  } = useWizardAccount();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showChangeForm, setShowChangeForm] = useState(false);
  const [isContinuing, setIsContinuing] = useState(false);

  const alreadyConnected = status?.account_connected && !connectionResult;

  async function handleConnect(e: FormEvent) {
    e.preventDefault();
    resetConnection();
    try {
      await connectAccount({ username, password });
    } catch {
      // Error state is tracked by TanStack Query via connectionError
    }
  }

  async function handleContinue() {
    setIsContinuing(true);
    try {
      await markStepComplete("/api/v1/wizard/connect-account/continue");
    } finally {
      setIsContinuing(false);
    }
  }

  // Just connected.
  if (connectionResult?.connected) {
    return (
      <>
        <h1 className="fa-h1-lg">Your account is connected</h1>
        <Notice tone="success" title="Connected to VoIP.ms">
          Balance: <span className="hb-mono">${connectionResult.balance}</span>
        </Notice>
        {connectionResult.low_balance_warning && (
          <Notice tone="warning" title="Your balance is low">
            Setup needs at least $5 in your VoIP.ms account.{" "}
            <a
              href="https://voip.ms/m/funds.php"
              target="_blank"
              rel="noopener noreferrer"
            >
              Add funds
            </a>
          </Notice>
        )}
      </>
    );
  }

  // Connected in an earlier visit: carry on, or connect a different account.
  if (alreadyConnected && !showChangeForm) {
    return (
      <>
        <h1 className="fa-h1-lg">Your VoIP.ms account is connected</h1>
        <p className="fa-lead">
          HowdyBox is linked to <b>{status?.account_username}</b>. Your phone
          line and number will be set up in this account.
        </p>
        <Button
          variant="primary"
          block
          onClick={handleContinue}
          disabled={isContinuing}
        >
          {isContinuing ? "Continuing…" : "Continue"}
        </Button>
        <Button
          variant="quiet"
          style={{ alignSelf: "center" }}
          onClick={() => setShowChangeForm(true)}
        >
          Use a different account
        </Button>
      </>
    );
  }

  return (
    <>
      <h1 className="fa-h1-lg">Connect your VoIP.ms account</h1>
      <p className="fa-lead">
        VoIP.ms is the phone carrier that carries this phone&apos;s calls.
        HowdyBox manages the phone through your VoIP.ms account&apos;s API, the
        connection VoIP.ms offers to apps, so it needs that account&apos;s email
        and API password.
      </p>

      {serverIp && (
        <>
          <SectionLabel>First, allow this server in VoIP.ms</SectionLabel>
          <List>
            <KeyValueRow
              label="Server IP address"
              trailing={<CopyButton value={serverIp} label="Copy IP address" />}
            >
              <span className="hb-mono">{serverIp}</span>
            </KeyValueRow>
          </List>
          <p className="fa-small">
            VoIP.ms only accepts API requests from addresses you allow. In
            VoIP.ms, go to Main Menu &rarr; SOAP &amp; REST/JSON API and add
            this IP address to the list of allowed addresses.
          </p>
          <SectionLabel>Then, connect your account</SectionLabel>
        </>
      )}

      <form onSubmit={handleConnect} className="fa-stack">
        <Field
          label="VoIP.ms email"
          type="email"
          autoComplete="username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          required
        />
        <Field
          label="API password"
          type="password"
          autoComplete="off"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          help={
            <>
              This is different from your VoIP.ms portal login password. Set it
              in VoIP.ms at Main Menu &rarr; SOAP &amp; REST/JSON API &rarr; API
              Password.
            </>
          }
        />

        {connectionError && (
          <Notice tone="danger" title="We couldn't connect to VoIP.ms">
            {connectionError.message}
            <span style={{ display: "block" }}>
              Check the email, the API password and the allowed IP address, then
              try again.
            </span>
          </Notice>
        )}

        <Button
          type="submit"
          variant="primary"
          block
          disabled={isConnecting || !username || !password}
        >
          {isConnecting ? "Connecting…" : "Connect account"}
        </Button>
      </form>
    </>
  );
}
