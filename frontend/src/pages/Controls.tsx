import { Fragment, useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { SetupPrompt } from "../components/SetupPrompt";
import { Page } from "../components/shell/AppShell";
import { Button } from "../components/ui/Button";
import { Notice } from "../components/ui/Notice";
import { useHasPhone } from "../hooks/useHasPhone";
import { useParentalControls } from "../hooks/useParentalControls";
import { useSelectedPhone } from "../hooks/useSelectedPhone";
import { AfterHours } from "./controls/AfterHours";
import { ControlsSwitch } from "./controls/ControlsSwitch";
import { InternationalCalls } from "./controls/InternationalCalls";
import { OtherCallers } from "./controls/OtherCallers";
import { TurnOnControls } from "./controls/TurnOnControls";
import { WhenItRings } from "./controls/WhenItRings";
import { WhoCanCall } from "./controls/WhoCanCall";

/** Who can call the phone, when it rings, and what it can dial. */
export function Controls() {
  const hasPhone = useHasPhone();
  const { selectedDid } = useSelectedPhone();
  const did = selectedDid ?? "";
  const {
    data: controls,
    isError,
    isNotConfigured,
    refetch,
  } = useParentalControls(did);

  // "?add=" (from a call's "Add to who can call") opens the add form in the
  // list below. A phone whose controls were never turned on has no list, so
  // drop it rather than let it open the form at some later time.
  const [searchParams, setSearchParams] = useSearchParams();
  const hasStrayAdd = isNotConfigured && searchParams.has("add");
  useEffect(() => {
    if (!hasStrayAdd) return;
    setSearchParams(
      (params) => {
        const next = new URLSearchParams(params);
        next.delete("add");
        return next;
      },
      { replace: true },
    );
  }, [hasStrayAdd, setSearchParams]);

  if (hasPhone === false) {
    return (
      <Page narrow>
        <SetupPrompt />
      </Page>
    );
  }

  if (!controls) {
    return (
      <Page narrow>
        <h1 className="fa-h1">Controls</h1>
        {isNotConfigured ? (
          <TurnOnControls key={did} did={did} />
        ) : isError ? (
          <Notice
            tone="danger"
            title="We couldn't load your controls."
            action={<Button onClick={() => void refetch()}>Try again</Button>}
          >
            Your rules are still in place. This is about the app, not the phone.
          </Notice>
        ) : (
          <p className="hb-muted" role="status">
            Loading controls…
          </p>
        )}
      </Page>
    );
  }

  // One column on a phone, in reading order. At desktop widths the hours sit
  // beside the list and the two switches.
  return (
    <Page>
      <h1 className="fa-h1">Controls</h1>
      <Fragment key={did}>
        <ControlsSwitch did={did} enabled={controls.enabled} />
        <div className="grid gap-4 md:grid-cols-2 md:grid-rows-[auto_auto_1fr] md:items-start md:gap-5">
          <WhoCanCall
            did={did}
            allowAll={controls.allow_all_callers}
            className="md:col-start-1 md:row-start-1"
          />
          <div className="fa-stack md:col-start-2 md:row-start-1 md:row-span-3">
            <WhenItRings
              did={did}
              schedules={controls.schedules}
              timezone={controls.timezone}
            />
            <AfterHours did={did} action={controls.after_hours_action} />
          </div>
          <OtherCallers
            did={did}
            allowAll={controls.allow_all_callers}
            className="md:col-start-1 md:row-start-2"
          />
          <InternationalCalls
            did={did}
            locked={controls.lock_international}
            className="md:col-start-1 md:row-start-3"
          />
        </div>
      </Fragment>
    </Page>
  );
}
