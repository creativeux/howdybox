import { useEffect, useState } from "react";
import { useWizard } from "../../hooks/useWizard";
import { useWizardRegistration } from "../../hooks/useWizardRegistration";
import type { WizardStatus } from "../../types/wizard";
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

export function TestCallStep({ status }: { status: WizardStatus }) {
  const { completeWizard, isCompleting } = useWizard();
  const { registrationStatus, isPolling, startPolling } =
    useWizardRegistration();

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
    await completeWizard();
  }

  return (
    <div className="space-y-6">
      {/* Registration status */}
      <div className="hb-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="p-6">
          <h3 className="mb-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
            Phone Registration
          </h3>
          {!registrationStatus?.registered ? (
            <div className="flex items-center gap-3">
              {isPolling && (
                <div className="h-4 w-4 animate-spin rounded-full border-2 border-[#c27d0e] border-t-transparent" />
              )}
              <p className="text-sm text-[#8c7e6e]">
                Waiting for your phone to connect...
              </p>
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
        <div className="hb-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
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
                    {TROUBLESHOOTING.incoming}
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
          <div className="hb-card overflow-hidden rounded-2xl border-[1.5px] border-[#a8d5b8] bg-[#f0faf3]">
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
