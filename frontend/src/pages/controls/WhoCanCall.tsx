import { Fragment, useEffect, useId, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Avatar } from "../../components/ui/Avatar";
import { Button } from "../../components/ui/Button";
import { Card, SectionLabel } from "../../components/ui/Card";
import { ConfirmDialog } from "../../components/ui/ConfirmDialog";
import { Icon } from "../../components/ui/Icon";
import { List } from "../../components/ui/ListRow";
import { Notice } from "../../components/ui/Notice";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { Switch } from "../../components/ui/Switch";
import {
  useAllowedContacts,
  useRemoveContact,
  useSetContactEmergency,
} from "../../hooks/useAllowedContacts";
import type { ContactResponse } from "../../types/parental-controls";
import { formatPhoneNumber } from "../../utils/phone";
import { ContactForm } from "./ContactForm";
import { SaveNote } from "./SaveNote";
import { useSavedSetting } from "./useSavedSetting";

/** What can be changed about one person: always rings, or remove. */
function ContactPanel({
  id,
  did,
  contact,
  isLastEmergency,
  onRemove,
}: {
  id: string;
  did: string;
  contact: ContactResponse;
  /** True when no one else is set to always ring. */
  isLastEmergency: boolean;
  onRemove: () => void;
}) {
  const { setEmergency } = useSetContactEmergency(did);
  const always = useSavedSetting(contact.emergency, (emergency, options) =>
    setEmergency({ contactId: contact.id, emergency }, options),
  );
  const [asking, setAsking] = useState(false);
  const name = contact.display_name;

  return (
    <div
      id={id}
      role="group"
      aria-label={`Change ${name}`}
      className="fa-stack border-t border-border"
      style={{ padding: "8px 16px 16px" }}
    >
      <Switch
        label="Always rings"
        checked={always.value}
        onChange={(next) =>
          !next && isLastEmergency ? setAsking(true) : always.change(next)
        }
        description={
          <>
            {always.value
              ? `${name} gets through at any hour, even outside your set hours.`
              : `${name} rings only during your set hours.`}{" "}
            <SaveNote
              state={always.state}
              error="We couldn't save that, so it's back to how it was. Try again in a moment."
            />
          </>
        }
      />
      <Button onClick={onRemove}>Remove {name}</Button>
      {asking && (
        <ConfirmDialog
          title={`Remove ${name} as an emergency contact?`}
          confirmLabel="Remove"
          tone="danger"
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false);
            always.change(false);
          }}
        >
          <p>What will change:</p>
          <ul>
            <li>Calls from {name} will only ring during your set hours.</li>
            <li>No one will be set to always ring through.</li>
            <li>911 always works.</li>
          </ul>
        </ConfirmDialog>
      )}
    </div>
  );
}

/** The people whose calls ring the phone. */
export function WhoCanCall({
  did,
  allowAll,
  className,
}: {
  did: string;
  /** Whether callers who are not on the list are let through. */
  allowAll: boolean;
  className?: string;
}) {
  const { data, isLoading, isError, refetch } = useAllowedContacts(did);
  const { removeContact, isPending: isRemoving } = useRemoveContact(did);
  const panelId = useId();

  const [openId, setOpenId] = useState<string | null>(null);
  // Arriving from a call ("Add to who can call") opens the form with that
  // caller's number filled in. Digits only: it comes from the address bar.
  const [searchParams, setSearchParams] = useSearchParams();
  // Fewer than ten digits is not a number anyone can be reached at (a
  // blocked or anonymous caller), so it opens nothing and is dropped.
  const requested = (searchParams.get("add") ?? "").replace(/\D/g, "");
  const numberToAdd = requested.length >= 10 ? requested : "";
  const [adding, setAdding] = useState(numberToAdd !== "");
  const hasUnusableAdd = searchParams.has("add") && numberToAdd === "";
  useEffect(() => {
    if (hasUnusableAdd) setSearchParams({}, { replace: true });
  }, [hasUnusableAdd, setSearchParams]);
  const doneAdding = () => {
    setAdding(false);
    if (searchParams.has("add")) setSearchParams({}, { replace: true });
  };
  const [removing, setRemoving] = useState<ContactResponse | null>(null);
  const [note, setNote] = useState<{ failed: boolean; text: string } | null>(
    null,
  );

  // After a removal the row that had focus is gone, and so is the button the
  // dialog would hand focus back to. Put it somewhere that still exists: the
  // "Add someone" button, or the section's heading while the form is open.
  const section = useRef<HTMLElement>(null);
  const addButton = useRef<HTMLButtonElement>(null);
  const [removals, setRemovals] = useState(0);
  useEffect(() => {
    if (removals === 0) return;
    (
      addButton.current ?? section.current?.querySelector<HTMLElement>("h2")
    )?.focus();
  }, [removals]);

  const contacts = data?.contacts ?? [];
  const emergencyCount = contacts.filter((c) => c.emergency).length;

  function remove(contact: ContactResponse) {
    const name = contact.display_name;
    removeContact(contact.id, {
      onSuccess: () => {
        setRemoving(null);
        setOpenId(null);
        setNote({ failed: false, text: `${name} was removed.` });
        setRemovals((n) => n + 1);
      },
      onError: () => {
        setRemoving(null);
        setNote({
          failed: true,
          text: `We couldn't remove ${name}, so they are still on the list. Try again in a moment.`,
        });
      },
    });
  }

  return (
    <section ref={section} className={`fa-stack ${className ?? ""}`}>
      <SectionLabel tabIndex={-1}>Who can call</SectionLabel>
      {isError ? (
        <Notice
          tone="danger"
          title="We couldn't load the list."
          action={<Button onClick={() => void refetch()}>Try again</Button>}
        >
          The list itself is safe. This is about the app, not the phone.
        </Notice>
      ) : isLoading ? (
        <p className="hb-muted" role="status">
          Loading the list…
        </p>
      ) : contacts.length === 0 ? (
        <Card>
          <p className="hb-muted" style={{ margin: 0 }}>
            No one is on the list yet. Add the people who can call this phone.
          </p>
        </Card>
      ) : (
        <List>
          {contacts.map((contact) => {
            const open = contact.id === openId;
            return (
              <Fragment key={contact.id}>
                <button
                  type="button"
                  className="hb-row fa-rowlink w-full text-left"
                  aria-expanded={open}
                  aria-controls={open ? panelId : undefined}
                  onClick={() => setOpenId(open ? null : contact.id)}
                >
                  <Avatar name={contact.display_name} />
                  <span className="hb-grow">
                    <span className="hb-name">{contact.display_name}</span>
                    <span className="hb-sub hb-mono">
                      {formatPhoneNumber(contact.phone_number)}
                    </span>
                  </span>
                  {contact.emergency && (
                    <StatusBadge tone="strong">Always rings</StatusBadge>
                  )}
                  <Icon name={open ? "chevron-down" : "chevron-right"} />
                </button>
                {open && (
                  <ContactPanel
                    id={panelId}
                    did={did}
                    contact={contact}
                    isLastEmergency={contact.emergency && emergencyCount === 1}
                    onRemove={() => setRemoving(contact)}
                  />
                )}
              </Fragment>
            );
          })}
        </List>
      )}
      {/* Always in the page, so that a new message is read out. */}
      <p
        className={note && !note.failed ? "fa-small" : "sr-only"}
        role="status"
      >
        {note && !note.failed ? note.text : ""}
      </p>
      {note?.failed && (
        <p className="fa-small text-danger" role="alert">
          {note.text}
        </p>
      )}
      {adding ? (
        <ContactForm
          did={did}
          initialPhone={numberToAdd}
          onCancel={doneAdding}
          onAdded={(name) => {
            doneAdding();
            setNote({ failed: false, text: `${name} was added.` });
          }}
        />
      ) : (
        <Button
          ref={addButton}
          block
          onClick={() => {
            setNote(null);
            setAdding(true);
          }}
        >
          Add someone
        </Button>
      )}
      <p className="fa-small">
        People marked &quot;Always rings&quot; get through at any hour. 911
        always works.
      </p>
      {removing && (
        <ConfirmDialog
          title={`Remove ${removing.display_name}?`}
          confirmLabel="Remove"
          tone="danger"
          busy={isRemoving}
          onCancel={() => setRemoving(null)}
          onConfirm={() => remove(removing)}
        >
          <p>What will change:</p>
          <ul>
            <li>
              {allowAll
                ? `${removing.display_name} can still call while other callers are let through.`
                : `Calls from ${removing.display_name} will go to voicemail instead of ringing the phone.`}
            </li>
            {removing.emergency && emergencyCount === 1 && (
              <li>No one will be set to always ring through.</li>
            )}
            <li>911 always works.</li>
          </ul>
        </ConfirmDialog>
      )}
    </section>
  );
}
