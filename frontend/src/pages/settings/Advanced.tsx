import { useCallback, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { SetupPrompt } from "../../components/SetupPrompt";
import { Page } from "../../components/shell/AppShell";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, SectionLabel } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { Notice } from "../../components/ui/Notice";
import { useEditionContext } from "../../hooks/useEditionContext";
import { useHasPhone } from "../../hooks/useHasPhone";
import { useSelectedPhone } from "../../hooks/useSelectedPhone";
import { useSnapshot } from "../../hooks/useSnapshot";
import { useSnapshotReport, useSnapshots } from "../../hooks/useSnapshots";
import { AdapterSettings } from "./advanced/AdapterSettings";
import { CaptureProgress } from "./advanced/CaptureProgress";
import { formatDay, formatTime, latest } from "./advanced/format";
import { History } from "./advanced/History";
import { ReportView } from "./advanced/ReportView";
import { SystemStatus } from "./advanced/SystemStatus";

/**
 * Settings > Help and troubleshooting > Advanced: the full diagnostic of the
 * carrier account and adapter, for households that run their own.
 */
export function Advanced() {
  const hasPhone = useHasPhone();
  const { selectedDid } = useSelectedPhone();
  const [searchParams, setSearchParams] = useSearchParams();
  const capture = useSnapshot();
  const snapshots = useSnapshots(selectedDid);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedReport = useSnapshotReport(selectedId);
  // The capture reads the whole provider account: only offered when the
  // household has a dedicated one (never under shared tenancy, WS4/WS6).
  const { isDedicatedTenancy: canCapture } = useEditionContext();

  // A link elsewhere can ask for a run with ?trigger=true; ask first.
  const showTriggerPrompt = searchParams.get("trigger") === "true";
  const dismissTrigger = useCallback(() => {
    setSearchParams({}, { replace: true });
  }, [setSearchParams]);

  const activeReport = capture.report ?? selectedReport.data ?? null;
  const showingReport = activeReport !== null && !capture.isCapturing;

  const handleBack = useCallback(() => {
    setSelectedId(null);
    capture.reset();
    void snapshots.refetch();
  }, [capture, snapshots]);

  if (hasPhone === false) {
    return (
      <Page narrow>
        <SetupPrompt />
      </Page>
    );
  }

  const lastRun = latest(snapshots.data);

  return (
    <Page>
      <Link className="fa-back" to="/settings/help">
        <Icon name="chevron-right" size={16} />
        Help and troubleshooting
      </Link>
      <h1 className="fa-h1">Advanced</h1>
      <p className="hb-muted">
        A full look at your VoIP.ms account (the phone carrier) and the adapter,
        the small box the phone plugs into. Technical terms are explained the
        first time they appear.
      </p>

      {capture.isCapturing && <CaptureProgress progress={capture.progress} />}

      {selectedReport.isLoading && !capture.isCapturing && (
        <p className="hb-muted" role="status">
          Opening the diagnostic…
        </p>
      )}

      {showingReport && activeReport && (
        <>
          <Button onClick={handleBack} style={{ alignSelf: "flex-start" }}>
            Back to all diagnostics
          </Button>
          <ReportView report={activeReport} />
        </>
      )}

      {!capture.isCapturing && !showingReport && (
        <>
          {capture.error && (
            <Notice
              tone="danger"
              title="The diagnostic did not finish."
              action={
                canCapture && (
                  <Button onClick={() => capture.start(selectedDid)}>
                    Try again
                  </Button>
                )
              }
            >
              {capture.error}
            </Notice>
          )}

          {selectedReport.isError && (
            <Notice
              tone="danger"
              title="We couldn't open that diagnostic."
              action={<Button onClick={handleBack}>Back to the list</Button>}
            >
              It is still saved. Go back and choose it again.
            </Notice>
          )}

          {canCapture &&
            (showTriggerPrompt ? (
              <Card>
                <div className="fa-stack">
                  <h2>
                    <b>Run a full diagnostic?</b>
                  </h2>
                  <p className="hb-muted">
                    It reads how your carrier account is set up and looks for
                    anything unusual. It takes about ten seconds and changes
                    nothing.
                  </p>
                  <Button
                    variant="primary"
                    block
                    onClick={() => {
                      dismissTrigger();
                      capture.start(selectedDid);
                    }}
                  >
                    Start the diagnostic
                  </Button>
                  <Button variant="quiet" block onClick={dismissTrigger}>
                    Not now
                  </Button>
                </div>
              </Card>
            ) : (
              <>
                <Button
                  variant="primary"
                  block
                  onClick={() => capture.start(selectedDid)}
                >
                  Run a full diagnostic
                </Button>
                <p className="fa-small">
                  {lastRun && (
                    <>
                      Last run {formatDay(lastRun.created_at)} at{" "}
                      <span className="hb-mono">
                        {formatTime(lastRun.created_at)}
                      </span>
                      .{" "}
                    </>
                  )}
                  It takes about ten seconds and changes nothing.
                </p>
              </>
            ))}

          <section className="fa-stack">
            <SectionLabel>Previous diagnostics</SectionLabel>
            <History
              snapshots={snapshots.data}
              isLoading={snapshots.isLoading}
              isError={snapshots.isError}
              onSelect={setSelectedId}
            />
          </section>

          <section className="fa-stack">
            <SectionLabel>System status</SectionLabel>
            <SystemStatus />
          </section>

          {selectedDid && (
            <section className="fa-stack">
              <SectionLabel>Adapter settings</SectionLabel>
              <AdapterSettings key={selectedDid} did={selectedDid} />
            </section>
          )}

          <section className="fa-stack">
            <SectionLabel>Setup</SectionLabel>
            <ButtonLink to="/setup" block>
              Run setup again
            </ButtonLink>
          </section>
        </>
      )}
    </Page>
  );
}
