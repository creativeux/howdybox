import { Notice } from "../../components/ui";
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
    <>
      <h1 className="fa-h1-lg">Setting up your phone service</h1>
      <p className="fa-lead">
        Your phone service is set up for you, so there is nothing to enter here.
      </p>
      {hasAdvanced ? (
        <Notice tone="success">Your phone service is ready.</Notice>
      ) : (
        <Notice>
          This can take a moment. The page will continue on its own when your
          phone service is ready.
        </Notice>
      )}
    </>
  );
}
