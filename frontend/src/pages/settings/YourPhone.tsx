import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { Page } from "../../components/shell/AppShell";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, SectionLabel } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { List } from "../../components/ui/ListRow";
import { PhoneNumber } from "../../components/ui/PhoneNumber";
import { useSupportedTimezones } from "../../hooks/useAllowedContacts";
import {
  useParentalControls,
  useSetTimezone,
} from "../../hooks/useParentalControls";
import { useSelectedPhone } from "../../hooks/useSelectedPhone";

function Timezone({ did, timezone }: { did: string; timezone: string }) {
  const selectId = useId();
  const [editing, setEditing] = useState(false);
  const { data: zones } = useSupportedTimezones(did);
  const { setTimezone, isPending, error, reset } = useSetTimezone(did);
  const name = zones?.find((z) => z.id === timezone)?.label ?? timezone;

  if (!editing) {
    return (
      <List>
        <div className="fa-kv">
          <span>
            <b style={{ display: "block" }}>{name}</b>
            <span className="fa-small">
              Used for your hours and call times.
            </span>
          </span>
          <Button
            variant="quiet"
            aria-label="Change timezone"
            onClick={() => setEditing(true)}
          >
            Change
          </Button>
        </div>
      </List>
    );
  }

  return (
    <Card style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div className={error ? "hb-field hb-field-error" : "hb-field"}>
        <label htmlFor={selectId}>Timezone</label>
        <select
          id={selectId}
          className="hb-input"
          value={timezone}
          disabled={isPending}
          aria-describedby={`${selectId}-note`}
          onChange={(e) =>
            setTimezone(e.target.value, { onSuccess: () => setEditing(false) })
          }
        >
          {/* Always offer the current value, even while the list loads. */}
          {!zones?.some((z) => z.id === timezone) && (
            <option value={timezone}>{timezone}</option>
          )}
          {zones?.map((z) => (
            <option key={z.id} value={z.id}>
              {z.label}
            </option>
          ))}
        </select>
        <p
          id={`${selectId}-note`}
          className="hb-field-help"
          role={error ? "alert" : undefined}
        >
          {error ? (
            <>
              <Icon name="error" size={14} />
              We couldn&apos;t change the timezone. Try again in a moment.
            </>
          ) : isPending ? (
            "Saving…"
          ) : (
            "Used for your hours and call times."
          )}
        </p>
      </div>
      <Button
        disabled={isPending}
        onClick={() => {
          reset();
          setEditing(false);
        }}
      >
        Cancel
      </Button>
    </Card>
  );
}

/** The selected phone: what it is called, its number and its timezone. */
export function YourPhone() {
  const { dids, selectedDid, isLoading } = useSelectedPhone();
  const phone = dids.find((d) => d.did === selectedDid);
  const controls = useParentalControls(phone?.did ?? "");

  return (
    <Page narrow>
      <Link className="fa-back" to="/settings">
        <Icon name="chevron-right" size={16} />
        Settings
      </Link>
      <h1 className="fa-h1">Your phone</h1>
      {phone ? (
        <>
          <Card style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            {phone.description && (
              <div>
                <p className="hb-label" style={{ marginBottom: 8 }}>
                  Phone name
                </p>
                <p>
                  <b>{phone.description}</b>
                </p>
              </div>
            )}
            <div>
              <p className="hb-label" style={{ marginBottom: 8 }}>
                Phone number
              </p>
              <PhoneNumber value={phone.did} copyable />
            </div>
          </Card>
          {controls.data && (
            <>
              <SectionLabel>Timezone</SectionLabel>
              <Timezone
                key={phone.did}
                did={phone.did}
                timezone={controls.data.timezone}
              />
            </>
          )}
          <SectionLabel>Another phone</SectionLabel>
          <ButtonLink to="/setup" block>
            Add another phone
          </ButtonLink>
          <p className="fa-small">
            Starts setup for a second phone with its own number.
          </p>
        </>
      ) : isLoading ? (
        <Card>
          <p className="hb-muted">Loading your phone…</p>
        </Card>
      ) : (
        <Card style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <p className="hb-muted">No phone is set up yet.</p>
          <ButtonLink to="/setup" variant="primary" block>
            Set up a phone
          </ButtonLink>
        </Card>
      )}
    </Page>
  );
}
