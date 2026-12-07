import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Field } from "../../components/ui/Field";
import { Notice } from "../../components/ui/Notice";
import { Switch } from "../../components/ui/Switch";
import { useAddContact } from "../../hooks/useAllowedContacts";

/** Adds one person to the list of who can call. */
export function ContactForm({
  did,
  initialPhone = "",
  onAdded,
  onCancel,
}: {
  did: string;
  /** A number to start with, e.g. a caller picked from the call list. */
  initialPhone?: string;
  /** Called with the person's name once they are saved. */
  onAdded: (name: string) => void;
  onCancel: () => void;
}) {
  const { addContact, isPending } = useAddContact(did);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState(initialPhone);
  const [emergency, setEmergency] = useState(false);
  const [checked, setChecked] = useState(false);
  const [failedFor, setFailedFor] = useState<string | null>(null);

  const cleanName = name.trim();
  const cleanPhone = phone.trim();
  // Ten digits at least: the area code and number. Anything shorter is no
  // number a caller can ring from, and the carrier would take it anyway.
  // Fifteen at most: no caller id is longer. The server checks the same.
  const digitCount = cleanPhone.replace(/\D/g, "").length;
  const phoneError = !cleanPhone
    ? "Enter a phone number, with its area code."
    : digitCount < 10
      ? "That number looks too short. Include the area code."
      : digitCount > 15
        ? "That number looks too long. Check it and try again."
        : undefined;

  function submit(e: FormEvent) {
    e.preventDefault();
    setChecked(true);
    setFailedFor(null);
    if (!cleanName || phoneError) return;
    addContact(
      { display_name: cleanName, phone_number: cleanPhone, emergency },
      {
        onSuccess: () => onAdded(cleanName),
        onError: () => setFailedFor(cleanName),
      },
    );
  }

  return (
    <Card>
      <form className="fa-stack" onSubmit={submit} noValidate>
        <h3 className="fa-h2" style={{ margin: 0 }}>
          Add someone
        </h3>
        <Field
          label="Name"
          value={name}
          maxLength={100}
          autoFocus
          autoComplete="off"
          onChange={(e) => setName(e.target.value)}
          error={checked && !cleanName ? "Enter a name." : undefined}
        />
        <Field
          label="Phone number"
          type="tel"
          mono
          value={phone}
          autoComplete="off"
          onChange={(e) => setPhone(e.target.value)}
          help="Include the area code."
          error={checked ? phoneError : undefined}
        />
        <Switch
          label="Always rings"
          description="Gets through at any hour, even outside your set hours."
          checked={emergency}
          onChange={setEmergency}
        />
        {failedFor && (
          <Notice tone="danger" title={`We couldn't add ${failedFor}.`}>
            Check the number has its area code and isn&apos;t already on your
            list, then try again.
          </Notice>
        )}
        <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
          <Button onClick={onCancel} disabled={isPending}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={isPending}>
            {isPending ? "Adding…" : "Add"}
          </Button>
        </div>
      </form>
    </Card>
  );
}
