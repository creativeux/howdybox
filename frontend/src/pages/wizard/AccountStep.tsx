import { useState, type ComponentType } from "react";
import { BYO_CREDENTIALS_STRATEGY } from "../../contexts/edition-context-value";
import { useEditionContext } from "../../hooks/useEditionContext";
import { useWizard } from "../../hooks/useWizard";
import { useWizardAccount } from "../../hooks/useWizardAccount";
import { ExternalProvisioningStep } from "./ExternalProvisioningStep";

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);

  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          // Clipboard API unavailable (e.g., HTTP context)
        }
      }}
      className="rounded border border-[#e0d8ca] px-2 py-0.5 text-[11px] font-medium text-[#8c7e6e] transition-colors hover:bg-[#f0ece4]"
    >
      {copied ? "Copied!" : "Copy"}
    </button>
  );
}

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
    return (
      <div
        className="h-40 animate-pulse rounded-2xl bg-[#ece6da]/60"
        aria-label="Loading"
      />
    );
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
  const [showHelp, setShowHelp] = useState(false);
  const [showChangeForm, setShowChangeForm] = useState(false);
  const [isContinuing, setIsContinuing] = useState(false);

  const alreadyConnected = status?.account_connected && !connectionResult;

  async function handleConnect(e: React.FormEvent) {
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

  // Show success after fresh connection
  if (connectionResult?.connected) {
    return (
      <div className="space-y-6">
        <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#a8d5b8] bg-[#f0faf3]">
          <div className="h-1 bg-[#2d7a4f]" />
          <div className="p-6">
            <div className="mb-2 flex items-center gap-2">
              <svg
                className="h-5 w-5 text-[#2d7a4f]"
                viewBox="0 0 20 20"
                fill="currentColor"
              >
                <path
                  fillRule="evenodd"
                  d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
                  clipRule="evenodd"
                />
              </svg>
              <h3 className="text-sm font-bold text-[#2d7a4f]">
                Account Connected
              </h3>
            </div>
            <p className="text-sm text-[#2c2316]">
              Balance:{" "}
              <span className="font-mono font-semibold">
                ${connectionResult.balance}
              </span>
            </p>
          </div>
        </div>

        {connectionResult.low_balance_warning && (
          <div className="rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] px-5 py-4">
            <p className="text-sm font-medium text-[#b83d2e]">
              Your balance is low. You&apos;ll need at least $5 for setup.{" "}
              <a
                href="https://voip.ms/m/funds.php"
                target="_blank"
                rel="noopener noreferrer"
                className="underline"
              >
                Add funds
              </a>
            </p>
          </div>
        )}
      </div>
    );
  }

  // Already connected from a previous session — show status with option to change
  if (alreadyConnected && !showChangeForm) {
    return (
      <div className="space-y-6">
        <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#a8d5b8] bg-[#f0faf3]">
          <div className="h-1 bg-[#2d7a4f]" />
          <div className="p-6">
            <div className="mb-2 flex items-center gap-2">
              <svg
                className="h-5 w-5 text-[#2d7a4f]"
                viewBox="0 0 20 20"
                fill="currentColor"
              >
                <path
                  fillRule="evenodd"
                  d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
                  clipRule="evenodd"
                />
              </svg>
              <h3 className="text-sm font-bold text-[#2d7a4f]">
                VoIP.ms Account Connected
              </h3>
            </div>
            <p className="text-sm text-[#8c7e6e]">
              Linked to{" "}
              <span className="font-medium text-[#2c2316]">
                {status?.account_username}
              </span>
            </p>
            <button
              type="button"
              onClick={() => setShowChangeForm(true)}
              className="mt-3 text-sm font-medium text-[#c27d0e] hover:text-[#a96b0c]"
            >
              Use Different Account
            </button>
          </div>
        </div>

        <button
          type="button"
          onClick={handleContinue}
          disabled={isContinuing}
          className="w-full rounded-lg bg-[#c27d0e] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
        >
          {isContinuing ? "Continuing..." : "Continue"}
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {serverIp && (
        <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
          <div className="h-1 bg-[#c27d0e]" />
          <div className="p-6">
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
              Step 1: Whitelist this IP in VoIP.ms
            </h3>
            <div className="flex items-center gap-3">
              <code className="rounded bg-[#f0ece4] px-3 py-1.5 font-mono text-sm font-semibold text-[#2c2316]">
                {serverIp}
              </code>
              <CopyButton text={serverIp} />
            </div>
            <p className="mt-2 text-xs text-[#8c7e6e]">
              Go to VoIP.ms &rarr; Main Menu &rarr; SOAP &amp; REST/JSON API
              &rarr; add this IP to the whitelist.
            </p>
          </div>
        </div>
      )}

      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="p-6">
          <h3 className="mb-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
            Step 2: Connect your account
          </h3>

          <form onSubmit={handleConnect} className="space-y-4">
            <div>
              <label
                htmlFor="api-username"
                className="mb-1 block text-sm font-medium text-[#2c2316]"
              >
                VoIP.ms Email
              </label>
              <input
                id="api-username"
                type="email"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="you@example.com"
                required
                className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none transition-colors focus:border-[#c27d0e]"
              />
            </div>

            <div>
              <label
                htmlFor="api-password"
                className="mb-1 block text-sm font-medium text-[#2c2316]"
              >
                API Password
              </label>
              <input
                id="api-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Your VoIP.ms API password"
                required
                className="w-full rounded-lg border-[1.5px] border-[#e0d8ca] bg-white px-3 py-2 text-sm text-[#2c2316] placeholder-[#b0a494] outline-none transition-colors focus:border-[#c27d0e]"
              />
              <button
                type="button"
                onClick={() => setShowHelp(!showHelp)}
                className="mt-1 text-xs text-[#c27d0e] hover:underline"
              >
                What&apos;s an API password?
              </button>
              {showHelp && (
                <p className="mt-1 rounded bg-[#f0ece4] p-2 text-xs text-[#8c7e6e]">
                  This is different from your VoIP.ms portal login password. Set
                  it at VoIP.ms &rarr; Main Menu &rarr; SOAP &amp; REST/JSON API
                  &rarr; API Password.
                </p>
              )}
            </div>

            {connectionError && (
              <div className="rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-3 py-2">
                <p className="text-sm text-[#b83d2e]">
                  {connectionError.message}
                </p>
              </div>
            )}

            <button
              type="submit"
              disabled={isConnecting || !username || !password}
              className="w-full rounded-lg bg-[#c27d0e] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
            >
              {isConnecting ? "Connecting..." : "Connect Account"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
