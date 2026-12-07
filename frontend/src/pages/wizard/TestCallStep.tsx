import { useEffect, useState } from "react";
import { useEditionContext } from "../../hooks/useEditionContext";
import { useWizard } from "../../hooks/useWizard";
import { useWizardATA } from "../../hooks/useWizardATA";
import { useWizardRegistration } from "../../hooks/useWizardRegistration";
import type { WizardCompleteResponse, WizardStatus } from "../../types/wizard";
import { formatPhoneNumber } from "../../utils/phone";

type TestResult = "pending" | "yes" | "no";

const TROUBLESHOOTING: Record<string, string> = {
  dial_tone:
    "Check that your phone is connected to the HT801's PHONE port. For rotary phones, make sure the DialGizmo is powered on. Try rebooting the HT801.",
  echo_test:
    "Audio issues usually mean a NAT or firewall problem. Verify that STUN server is set to stun.voip.ms and random SIP/RTP ports are enabled.",
  incoming:
    "If outbound works but inbound doesn't ring, check DID routing in VoIP.ms — it should point to your sub-account. For rotary phones, verify the yellow wire is connected.",
};

// Under shared provider tenancy the household has no provider portal of its
// own, so the tip must not send them there.
const INCOMING_TIP_NO_PORTAL =
  "If outbound works but inbound doesn't ring: for rotary phones, verify the yellow wire is connected.";

export function TestCallStep({
  status,
  onComplete,
}: {
  status: WizardStatus;
  onComplete: (result: WizardCompleteResponse) => void;
}) {
  const { completeWizard, isCompleting } = useWizard();
  const { isDedicatedTenancy } = useEditionContext();
  const { config: ataConfig } = useWizardATA();
  const { registrationStatus, isPolling, startPolling } =
    useWizardRegistration();
  const [showAtaSettings, setShowAtaSettings] = useState(false);

  const [tests, setTests] = useState<{
    dialTone: TestResult;
    echoTest: TestResult;
    incoming: TestResult;
  }>({
    dialTone: "pending",
    echoTest: "pending",
    incoming: "pending",
  });

  const [showTroubleshooting, setShowTroubleshooting] = useState<string | null>(
    null,
  );

  const phoneNumber = status.phone_id
    ? status.step_data?.did
      ? formatPhoneNumber(status.step_data.did as string)
      : "your phone number"
    : "your phone number";

  useEffect(() => {
    startPolling();
  }, [startPolling]);

  const allPassed =
    tests.dialTone === "yes" &&
    tests.echoTest === "yes" &&
    tests.incoming === "yes";

  function handleTestResult(
    test: "dialTone" | "echoTest" | "incoming",
    result: TestResult,
  ) {
    setTests((prev) => ({ ...prev, [test]: result }));
    if (result === "no") {
      const key =
        test === "dialTone"
          ? "dial_tone"
          : test === "echoTest"
            ? "echo_test"
            : "incoming";
      setShowTroubleshooting(key);
    } else {
      setShowTroubleshooting(null);
    }
  }

  async function handleComplete() {
    const result = await completeWizard();
    onComplete(result);
  }

  return (
    <div className="space-y-6">
      {/* Registration status */}
      <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="p-6">
          <h3 className="mb-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
            Phone Registration
          </h3>
          {!registrationStatus?.registered ? (
            <div>
              <div className="flex items-center gap-3">
                {isPolling && (
                  <div className="h-4 w-4 animate-spin rounded-full border-2 border-[#c27d0e] border-t-transparent" />
                )}
                <p className="text-sm text-[#8c7e6e]">
                  Waiting for your phone to connect...
                </p>
              </div>

              {ataConfig && (
                <div className="mt-4">
                  <button
                    type="button"
                    onClick={() => setShowAtaSettings((v) => !v)}
                    className="flex items-center gap-1 text-xs font-medium text-[#8c7e6e] hover:text-[#2c2316]"
                  >
                    <svg
                      className={`h-3 w-3 transition-transform ${showAtaSettings ? "rotate-90" : ""}`}
                      viewBox="0 0 20 20"
                      fill="currentColor"
                    >
                      <path
                        fillRule="evenodd"
                        d="M7.21 14.77a.75.75 0 01.02-1.06L11.168 10 7.23 6.29a.75.75 0 111.04-1.08l4.5 4.25a.75.75 0 010 1.08l-4.5 4.25a.75.75 0 01-1.06-.02z"
                        clipRule="evenodd"
                      />
                    </svg>
                    ATA Settings Reference
                  </button>
                  {showAtaSettings && (
                    <div className="mt-2 space-y-1 rounded-lg bg-[#f5f1ea] px-3 py-2 font-mono text-xs text-[#2c2316]">
                      <div className="flex justify-between">
                        <span className="text-[#8c7e6e]">SIP Server</span>
                        <span>{ataConfig.primary_sip_server}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-[#8c7e6e]">SIP User ID</span>
                        <span>{ataConfig.sip_user_id}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-[#8c7e6e]">Auth ID</span>
                        <span>{ataConfig.authenticate_id}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-[#8c7e6e]">Auth Password</span>
                        <span>{ataConfig.authenticate_password}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-[#8c7e6e]">NAT</span>
                        <span>{ataConfig.nat_traversal}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-[#8c7e6e]">STUN Server</span>
                        <span>{ataConfig.stun_server}</span>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <div className="h-2.5 w-2.5 rounded-full bg-[#2d7a4f]" />
              <p className="text-sm font-medium text-[#2d7a4f]">
                Connected to {registrationStatus.server}
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Test steps */}
      {registrationStatus?.registered && (
        <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
          <div className="h-1 bg-[#c27d0e]" />
          <div className="divide-y divide-[#e0d8ca] p-6">
            {/* Test 1: Dial tone */}
            <div className="pb-4">
              <p className="mb-2 text-sm font-medium text-[#2c2316]">
                1. Pick up the phone. Do you hear a dial tone?
              </p>
              <div className="flex gap-2">
                {(["yes", "no"] as const).map((answer) => (
                  <button
                    key={answer}
                    type="button"
                    onClick={() => handleTestResult("dialTone", answer)}
                    className={`rounded-lg px-4 py-1.5 text-sm font-medium transition-all ${
                      tests.dialTone === answer
                        ? answer === "yes"
                          ? "bg-[#2d7a4f] text-white"
                          : "bg-[#b83d2e] text-white"
                        : "border-[1.5px] border-[#e0d8ca] text-[#8c7e6e] hover:bg-[#f0ece4]"
                    }`}
                  >
                    {answer === "yes" ? "Yes" : "No"}
                  </button>
                ))}
              </div>
              {showTroubleshooting === "dial_tone" && (
                <p className="mt-2 rounded bg-[#fdf5f0] p-2 text-xs text-[#8c7e6e]">
                  {TROUBLESHOOTING.dial_tone}
                </p>
              )}
            </div>

            {/* Test 2: Echo test */}
            {tests.dialTone === "yes" && (
              <div className="py-4">
                <p className="mb-2 text-sm font-medium text-[#2c2316]">
                  2. Dial 4443. Do you hear your voice echoed back?
                </p>
                <div className="flex gap-2">
                  {(["yes", "no"] as const).map((answer) => (
                    <button
                      key={answer}
                      type="button"
                      onClick={() => handleTestResult("echoTest", answer)}
                      className={`rounded-lg px-4 py-1.5 text-sm font-medium transition-all ${
                        tests.echoTest === answer
                          ? answer === "yes"
                            ? "bg-[#2d7a4f] text-white"
                            : "bg-[#b83d2e] text-white"
                          : "border-[1.5px] border-[#e0d8ca] text-[#8c7e6e] hover:bg-[#f0ece4]"
                      }`}
                    >
                      {answer === "yes" ? "Yes" : "No"}
                    </button>
                  ))}
                </div>
                {showTroubleshooting === "echo_test" && (
                  <p className="mt-2 rounded bg-[#fdf5f0] p-2 text-xs text-[#8c7e6e]">
                    {TROUBLESHOOTING.echo_test}
                  </p>
                )}
              </div>
            )}

            {/* Test 3: Incoming call */}
            {tests.echoTest === "yes" && (
              <div className="pt-4">
                <p className="mb-2 text-sm font-medium text-[#2c2316]">
                  3. Call {phoneNumber} from your cell phone. Does the phone
                  ring?
                </p>
                <div className="flex gap-2">
                  {(["yes", "no"] as const).map((answer) => (
                    <button
                      key={answer}
                      type="button"
                      onClick={() => handleTestResult("incoming", answer)}
                      className={`rounded-lg px-4 py-1.5 text-sm font-medium transition-all ${
                        tests.incoming === answer
                          ? answer === "yes"
                            ? "bg-[#2d7a4f] text-white"
                            : "bg-[#b83d2e] text-white"
                          : "border-[1.5px] border-[#e0d8ca] text-[#8c7e6e] hover:bg-[#f0ece4]"
                      }`}
                    >
                      {answer === "yes" ? "Yes" : "No"}
                    </button>
                  ))}
                </div>
                {showTroubleshooting === "incoming" && (
                  <p className="mt-2 rounded bg-[#fdf5f0] p-2 text-xs text-[#8c7e6e]">
                    {isDedicatedTenancy
                      ? TROUBLESHOOTING.incoming
                      : INCOMING_TIP_NO_PORTAL}
                  </p>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* All passed */}
      {allPassed && (
        <div className="space-y-4">
          <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#a8d5b8] bg-[#f0faf3]">
            <div className="h-1 bg-[#2d7a4f]" />
            <div className="p-6 text-center">
              <p className="mb-1 text-3xl">🎉</p>
              <h3 className="text-lg font-bold text-[#2d7a4f]">
                Your phone is ready!
              </h3>
              <p className="mt-1 text-sm text-[#8c7e6e]">
                All tests passed. Your phone is working perfectly.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleComplete}
            disabled={isCompleting}
            className="w-full rounded-lg bg-[#c27d0e] px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#a96b0c] active:scale-[0.97] disabled:opacity-50"
          >
            {isCompleting ? "Finishing..." : "Complete Setup"}
          </button>
        </div>
      )}
    </div>
  );
}
