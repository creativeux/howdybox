import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { Page } from "../../components/shell/AppShell";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card, SectionLabel } from "../../components/ui/Card";
import { Field } from "../../components/ui/Field";
import { Icon } from "../../components/ui/Icon";
import { List } from "../../components/ui/ListRow";
import { Notice } from "../../components/ui/Notice";
import { PhoneNumber } from "../../components/ui/PhoneNumber";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { useSupportedTimezones } from "../../hooks/useAllowedContacts";
import {
  useParentalControls,
  useSetTimezone,
} from "../../hooks/useParentalControls";
import {
  useE911Address,
  useE911AddressTypes,
  useRenamePhone,
  useSaveE911Address,
} from "../../hooks/usePhoneSettings";
import { useAuth } from "../../hooks/useAuth";
import { hoursTurnedDown } from "../../hooks/usePhoneSchedule";
import { E911AddressForm } from "../../components/E911AddressForm";
import type { E911Address } from "../../api/generated/models";
import { useSelectedPhone } from "../../hooks/useSelectedPhone";
import { useWizard } from "../../hooks/useWizard";

/** The address emergency services are sent to, as the carrier holds it. */
function Address911({ did }: { did: string }) {
  const e911 = useE911Address(did);
  const [editing, setEditing] = useState(false);
  // Set when the person asks to look again after a save whose outcome is
  // unknown: until that answer arrives, what is shown is not current.
  const [rechecking, setRechecking] = useState(false);

  if (e911.isLoading || (rechecking && e911.isFetching)) {
    return (
      <Card>
        <p className="hb-muted" role="status">
          Checking the address on file…
        </p>
      </Card>
    );
  }
  // A failed check is shown as such even if an older answer is held: it is
  // never presented as the address on file now.
  if (e911.isError || !e911.data) {
    return (
      <Notice
        tone="external"
        title="We couldn't check the 911 address just now."
        action={<Button onClick={() => void e911.refetch()}>Try again</Button>}
      >
        This is about reaching your phone carrier, not about the address itself.
      </Notice>
    );
  }
  const { address } = e911.data;
  if (editing) {
    return (
      <Address911Editor
        did={did}
        current={address ?? null}
        onDone={() => setEditing(false)}
        onCheck={() => {
          setEditing(false);
          setRechecking(true);
          void e911.refetch();
        }}
      />
    );
  }
  if (!address) {
    return (
      <Notice
        tone="danger"
        title="No 911 address is on file."
        action={
          <Button variant="primary" onClick={() => setEditing(true)}>
            Add an address
          </Button>
        }
      >
        911 calls from this phone may not connect, and the carrier may charge
        for each attempt.
      </Notice>
    );
  }
  const unit = [address.address_type, address.address_number]
    .filter(Boolean)
    .join(" ");
  return (
    <List>
      <div className="fa-kv">
        <address style={{ fontStyle: "normal", minWidth: 0 }}>
          <b style={{ display: "block" }}>
            {address.street_number} {address.street_name}
            {address.address_number && unit ? `, ${unit}` : ""}
          </b>
          <span style={{ display: "block" }}>
            {address.city}, {address.state} {address.zip_code}
          </span>
          <span className="fa-small">
            Emergency services are sent here if the phone calls 911.
          </span>
        </address>
        <StatusBadge tone="success">On file</StatusBadge>
      </div>
      <div className="fa-kv">
        <Button onClick={() => setEditing(true)}>Change address</Button>
      </div>
    </List>
  );
}

function Address911Editor({
  did,
  current,
  onDone,
  onCheck,
}: {
  did: string;
  current: E911Address | null;
  onDone: () => void;
  /** Leave the form and read the address on file again. */
  onCheck: () => void;
}) {
  const { user } = useAuth();
  const types = useE911AddressTypes(true);
  const save = useSaveE911Address(did);
  const [first = "", ...rest] = (current?.full_name ?? user?.name ?? "")
    .trim()
    .split(/\s+/);

  return (
    <Card>
      <p className="hb-muted" style={{ marginBottom: 16 }}>
        Use the home where the phone is plugged in. A P.O. box won&apos;t work.{" "}
        {!current &&
          "Your phone carrier charges for 911 service: $1.50 to set up, then $1.50 a month."}
      </p>
      <E911AddressForm
        addressTypes={types.data?.address_types ?? []}
        loadingTypes={types.isLoading}
        typesFailed={types.isError}
        onRetryTypes={() => void types.refetch()}
        defaults={{
          firstName: first,
          lastName: rest.join(" "),
          // The contact email given with the address; the signed-in
          // person's only when there is none on file.
          email: current?.email || user?.email || "",
          addressType: current?.address_type,
          street_number: current?.street_number,
          street_name: current?.street_name,
          address_number: current?.address_number,
          city: current?.city,
          state: current?.state,
          zip_code: current?.zip_code,
        }}
        busy={save.isPending}
        onCancel={onDone}
        onSubmit={(address) => save.mutate(address, { onSuccess: onDone })}
        error={
          save.isError &&
          (save.outcomeUnknown ? (
            <Notice
              tone="danger"
              title="We don't know if this address was saved"
              action={
                <Button onClick={onCheck}>Check the address on file</Button>
              }
            >
              The save may or may not have gone through. Check the address on
              file before trying again.
            </Notice>
          ) : (
            <Notice tone="danger" title="We couldn't save this address">
              {save.errorMessage}{" "}
              {current && "The address already on file is unchanged."}
            </Notice>
          ))
        }
      />
    </Card>
  );
}

/** The household's own name for the phone, saved when the field is left. */
function PhoneNameField({
  did,
  name,
  placeholder,
}: {
  did: string;
  name: string;
  placeholder: string;
}) {
  const [value, setValue] = useState(name);
  const [saved, setSaved] = useState(false);
  const { rename, isPending, isError, reset } = useRenamePhone(did);

  const save = () => {
    const next = value.trim().replace(/\s+/g, " ");
    if (next === name) return;
    rename(next, { onSuccess: () => setSaved(true) });
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <Field
        label="Phone name"
        value={value}
        maxLength={60}
        placeholder={placeholder || "Kitchen phone"}
        disabled={isPending}
        error={
          isError
            ? "We couldn't save the name. Try again in a moment."
            : undefined
        }
        help={
          isPending
            ? "Saving…"
            : saved
              ? "Saved."
              : "What your family calls this phone."
        }
        onChange={(e) => {
          setValue(e.target.value);
          setSaved(false);
          if (isError) reset();
        }}
        onBlur={save}
      />
    </form>
  );
}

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
          {error && hoursTurnedDown(error) ? (
            <>
              <Icon name="error" size={14} />
              Your phone&apos;s hours don&apos;t fit that timezone yet: they end
              too late or start too early there. Change them in{" "}
              <Link to="/controls">Controls</Link> first.
            </>
          ) : error ? (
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
  // Setup already under way: say so, as Home does, rather than offer to start.
  const inSetup = Boolean(useWizard().status);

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
            <PhoneNameField
              key={phone.did}
              did={phone.did}
              name={phone.friendly_name ?? ""}
              placeholder={phone.description}
            />
            <div>
              <p className="hb-label" style={{ marginBottom: 8 }}>
                Phone number
              </p>
              <PhoneNumber value={phone.did} copyable />
            </div>
          </Card>
          <SectionLabel>911 address</SectionLabel>
          <Address911 key={phone.did} did={phone.did} />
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
          <p className="hb-muted">
            {inSetup
              ? "Your phone is almost ready. Pick up setup where you left off."
              : "No phone is set up yet."}
          </p>
          <ButtonLink to="/setup" variant="primary" block>
            {inSetup ? "Continue setup" : "Set up a phone"}
          </ButtonLink>
        </Card>
      )}
    </Page>
  );
}
