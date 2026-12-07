import { CheckLine } from "../../../components/ui/CheckLine";
import { List } from "../../../components/ui/ListRow";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import type { SnapshotReport } from "../../../types/snapshot";
import {
  SEVERITY_LABEL,
  SEVERITY_TONE,
  findingCount,
  groupFindings,
} from "./format";
import { RegistrationIntervalFix } from "./RegistrationIntervalFix";

const REGISTRATION_INTERVAL_FLAG = "long_registration_interval";

/** What a diagnostic found, most serious first. */
export function Findings({ report }: { report: SnapshotReport }) {
  const groups = groupFindings(report.anomalies);

  return (
    <>
      {groups.map(({ severity, flags }) => (
        <section
          key={severity}
          className="fa-stack"
          style={{ gap: 8 }}
          aria-label={`${SEVERITY_LABEL[severity]} findings`}
        >
          <h3>
            <StatusBadge tone={SEVERITY_TONE[severity]}>
              {SEVERITY_LABEL[severity]}
            </StatusBadge>{" "}
            <span className="fa-small">{findingCount(flags.length)}</span>
          </h3>
          <List>
            {flags.map((flag) => (
              <CheckLine
                key={flag.id}
                tone={SEVERITY_TONE[severity]}
                title={flag.title}
                detail={flag.detail}
              >
                <span className="fa-small">
                  Area: {flag.section}
                  {flag.actionable && ". You can act on this one."}
                </span>
                {flag.id === REGISTRATION_INTERVAL_FLAG && (
                  <RegistrationIntervalFix
                    snapshotValue={
                      report.snapshot_data.sub_account_config?.max_expiry
                    }
                  />
                )}
              </CheckLine>
            ))}
          </List>
        </section>
      ))}
    </>
  );
}
