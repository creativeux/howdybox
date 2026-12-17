import { useEffect, useState, type ReactNode } from "react";
import { ApiError } from "../../api/client";
import {
  Button,
  Card,
  Icon,
  KeyValueRow,
  List,
  Notice,
} from "../../components/ui";
import { useEditionContext } from "../../hooks/useEditionContext";
import { useWizard } from "../../hooks/useWizard";
import { useWizardATA } from "../../hooks/useWizardATA";
import { useWizardRegistration } from "../../hooks/useWizardRegistration";
import type { WizardCompleteResponse, WizardStatus } from "../../types/wizard";
import { formatPhoneNumber } from "../../utils/phone";
import { ataSettings } from "./ataSettings";

type TestResult = "pending" | "yes" | "no";
type TestName = "dialTone" | "echoTest" | "incoming";

const DIAL_TONE_TIP =
  "Check that your phone is plugged into the HT801's PHONE port. For rotary phones, make sure the DialGizmo is powered on. Then try restarting the HT801.";
const DIAL_TONE_TIP_PUSH_BUTTON =
  "Check that your phone is plugged into the HT801's PHONE port. Then try restarting the HT801.";

// With its own carrier account the household can check the number's routing
// in the carrier's portal. Under shared provider tenancy it has no portal of
// its own, so the tip must not send it there.
const INCOMING_TIP_PORTAL =
  "If calling out works but the phone doesn't ring, check the number's routing in VoIP.ms (DID routing): it should point to this phone's sub-account. For rotary phones, check that the yellow wire is connected.";
const INCOMING_TIP_NO_PORTAL =
  "If calling out works but the phone doesn't ring: for rotary phones, check that the yellow wire is connected.";
const INCOMING_TIP_PUSH_BUTTON =
  "If calling out works but the phone doesn't ring, check that its ringer is turned on.";

// The household does not configure the adapter, so it is not sent into it.
const ECHO_TIP_MANAGED =
  "Sound problems usually mean the home network is getting in the way of the call. Unplug the adapter's power, wait ten seconds, plug it back in, then try again.";

function echoTip(stunServer: string | undefined) {
  const stun = stunServer
    ? `STUN Server is set to ${stunServer}`
    : "STUN Server matches the adapter settings";
  return `Sound problems usually mean the home network is getting in the way of the call. In the adapter, check that ${stun} and that both random port settings are set to Yes.`;
}

function Question({
  number,
  question,
  answer,
  onAnswer,
  tip,
}: {
  number: number;
  question: string;
  answer: TestResult;
  onAnswer: (answer: "yes" | "no") => void;
  /** What to try, shown after a "No". */
  tip?: ReactNode;
}) {
  return (
    <Card className="fa-stack" role="group" aria-label={`Check ${number}`}>
      <b>
        {number}. {question}
      </b>
      <div className="fa-line">
        {(["yes", "no"] as const).map((option) => {
          const chosen = answer === option;
          return (
            <Button
              key={option}
              aria-pressed={chosen}
              style={
                chosen
                  ? {
                      borderColor: "var(--primary)",
                      background: "var(--primary-tint)",
                    }
                  : undefined
              }
              onClick={() => onAnswer(option)}
            >
              {chosen && <Icon name="check" size={16} />}
              {option === "yes" ? "Yes" : "No"}
            </Button>
          );
        })}
      </div>
      {tip && (
        <Notice tone="warning" title="Try this">
          {tip}
        </Notice>
      )}
    </Card>
  );
}

export function TestCallStep({
  status,
  support,
  pushButton = false,
  onComplete,
}: {
  status: WizardStatus;
  /** Who to ask when trying again does not help, as a sentence. */
  support?: ReactNode;
  /** The phone is known not to be rotary: leave out what only those need. */
  pushButton?: boolean;
  onComplete: (result: WizardCompleteResponse) => void;
}) {
  const { completeWizard, isCompleting } = useWizard();
  const { isDedicatedTenancy, lineCredentialsManaged, isLoading } =
    useEditionContext();
  const { config: ataConfig } = useWizardATA({
    enabled: !isLoading && !lineCredentialsManaged,
  });
  const { registrationStatus, isPolling, startPolling } =
    useWizardRegistration();
  const [showAtaSettings, setShowAtaSettings] = useState(false);
  const [finishError, setFinishError] = useState<unknown>(null);

  const [tests, setTests] = useState<Record<TestName, TestResult>>({
    dialTone: "pending",
    echoTest: "pending",
    incoming: "pending",
  });

  const [showTroubleshooting, setShowTroubleshooting] =
    useState<TestName | null>(null);

  const bought = status.step_data?.did_purchase as { did?: string } | undefined;
  const did = bought?.did ?? (status.step_data?.did as string | undefined);
  const phoneNumber =
    status.phone_id && did ? formatPhoneNumber(did) : "your phone number";

  useEffect(() => {
    startPolling();
  }, [startPolling]);

  const allPassed =
    tests.dialTone === "yes" &&
    tests.echoTest === "yes" &&
    tests.incoming === "yes";

  function handleTestResult(test: TestName, result: TestResult) {
    setTests((prev) => ({ ...prev, [test]: result }));
    setShowTroubleshooting(result === "no" ? test : null);
  }

  async function handleComplete() {
    setFinishError(null);
    let result: WizardCompleteResponse;
    try {
      result = await completeWizard();
    } catch (error) {
      setFinishError(error);
      return;
    }
    onComplete(result);
  }

  const connected = !!registrationStatus?.registered;

  return (
    <>
      {connected && lineCredentialsManaged && (
        <Notice tone="success" title="Your adapter is connected">
          It set itself up and the line is live.
        </Notice>
      )}
      <h1 className="fa-h1-lg">Test the phone</h1>
      <p className="fa-lead">
        {connected && lineCredentialsManaged
          ? "We'll check three things together: a dial tone, a call out and a call in."
          : "Once the phone connects, we'll check three things together: a dial tone, a call out and a call in."}
      </p>

      {connected ? (
        lineCredentialsManaged ? null : (
          <Notice tone="success" title="Your phone is connected">
            {isDedicatedTenancy && registrationStatus.server
              ? `Carrier server: ${registrationStatus.server}`
              : "The adapter has signed in and the line is live."}
          </Notice>
        )
      ) : (
        <>
          <Notice title="Waiting for your phone to connect…">
            {isPolling
              ? "We're checking every few seconds. This can take a minute after the adapter restarts."
              : "Make sure the adapter is powered on and plugged into your router."}
          </Notice>

          {ataConfig && (
            <>
              <Button
                variant="quiet"
                style={{ alignSelf: "flex-start" }}
                aria-expanded={showAtaSettings}
                onClick={() => setShowAtaSettings((v) => !v)}
              >
                <Icon
                  name={showAtaSettings ? "chevron-down" : "chevron-right"}
                  size={16}
                />
                Check the adapter settings
              </Button>
              {showAtaSettings && (
                <List>
                  {ataSettings(ataConfig)
                    .slice(0, 6)
                    .map(({ label, value }) => (
                      <KeyValueRow key={label} label={label}>
                        <span
                          className="hb-mono"
                          style={{ overflowWrap: "anywhere" }}
                        >
                          {value}
                        </span>
                      </KeyValueRow>
                    ))}
                </List>
              )}
            </>
          )}
        </>
      )}

      {connected && (
        <>
          <Question
            number={1}
            question="Pick up the phone. Do you hear a dial tone?"
            answer={tests.dialTone}
            onAnswer={(a) => handleTestResult("dialTone", a)}
            tip={
              showTroubleshooting === "dialTone" &&
              (pushButton ? DIAL_TONE_TIP_PUSH_BUTTON : DIAL_TONE_TIP)
            }
          />

          {tests.dialTone === "yes" && (
            <Question
              number={2}
              question="Dial 4443. Do you hear your voice echoed back?"
              answer={tests.echoTest}
              onAnswer={(a) => handleTestResult("echoTest", a)}
              tip={
                showTroubleshooting === "echoTest" &&
                (lineCredentialsManaged ? (
                  <>
                    {ECHO_TIP_MANAGED} {support}
                  </>
                ) : (
                  echoTip(ataConfig?.stun_server)
                ))
              }
            />
          )}

          {tests.echoTest === "yes" && (
            <Question
              number={3}
              question={`Call ${phoneNumber} from your mobile phone. Does the phone ring?`}
              answer={tests.incoming}
              onAnswer={(a) => handleTestResult("incoming", a)}
              tip={
                showTroubleshooting === "incoming" &&
                (isDedicatedTenancy
                  ? INCOMING_TIP_PORTAL
                  : pushButton
                    ? INCOMING_TIP_PUSH_BUTTON
                    : INCOMING_TIP_NO_PORTAL)
              }
            />
          )}
        </>
      )}

      {allPassed && (
        <>
          <Notice tone="success" title="Your phone is ready">
            All three checks passed.
          </Notice>
          {finishError !== null && (
            <Notice tone="danger" title="We couldn't finish setup">
              {/* Only a household with its own carrier account can act on
                  what the carrier said. */}
              {isDedicatedTenancy &&
              finishError instanceof ApiError &&
              typeof finishError.detail === "string"
                ? finishError.detail
                : "The phone company may be slow right now. Wait a minute, then try again."}{" "}
              {support}
            </Notice>
          )}
          <Button
            variant="primary"
            block
            onClick={handleComplete}
            disabled={isCompleting}
          >
            {isCompleting ? "Finishing…" : "Finish setup"}
          </Button>
        </>
      )}
    </>
  );
}
