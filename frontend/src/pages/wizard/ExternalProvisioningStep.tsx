import { useWizardStepPolling } from "../../hooks/useWizard";

/**
 * Account-connection step for any provisioning strategy other than BYO
 * credentials: the household's phone service is set up by the deployment,
 * so there is nothing to enter. Polls wizard status; the wizard moves on by
 * itself once the step is complete. A managed frontend replaces this with
 * its own flow.
 */
export function ExternalProvisioningStep() {
  const { hasAdvanced } = useWizardStepPolling("account_connection");

  return (
    <div className="space-y-6">
      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 animate-pulse bg-[#c27d0e]" />
        <div className="flex items-start gap-3 p-6">
          <span className="relative mt-1 flex h-3 w-3 shrink-0">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#c27d0e] opacity-75" />
            <span className="relative inline-flex h-3 w-3 rounded-full bg-[#c27d0e]" />
          </span>
          <div>
            <h3 className="text-sm font-bold text-[#2c2316]">
              Setting up your phone service
            </h3>
            <p className="mt-1 text-sm text-[#8c7e6e]" role="status">
              {hasAdvanced
                ? "Your phone service is ready."
                : "Your phone service is provisioned automatically. This page will continue on its own when it's ready."}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
