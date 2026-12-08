import { useState } from "react";
import { Link } from "react-router-dom";
import { Page } from "../../components/shell/AppShell";
import { Button } from "../../components/ui/Button";
import { Card, SectionLabel } from "../../components/ui/Card";
import { Field } from "../../components/ui/Field";
import { Icon } from "../../components/ui/Icon";
import { KeyValueRow, List } from "../../components/ui/ListRow";
import { Notice } from "../../components/ui/Notice";
import { useAuth } from "../../hooks/useAuth";
import { useAuthConfig } from "../../hooks/useAuthConfig";
import { useSendConfirmation } from "../../hooks/useEmailConfirmation";
import { useUpdateProfile } from "../../hooks/useUpdateProfile";

const METHOD_NAMES: Record<string, string> = {
  password: "Email and password",
  google: "Google",
  facebook: "Facebook",
};

function NameForm({ name }: { name: string }) {
  const [value, setValue] = useState(name);
  const [saved, setSaved] = useState(false);
  const { updateName, isPending, isError, reset } = useUpdateProfile();
  const next = value.trim().replace(/\s+/g, " ");
  const changed = next !== name;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (!changed || !next) return;
        updateName(next, { onSuccess: () => setSaved(true) });
      }}
    >
      <Card style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <Field
          label="Name"
          value={value}
          maxLength={100}
          autoComplete="name"
          disabled={isPending}
          error={
            isError
              ? "We couldn't save your name. Try again in a moment."
              : !next
                ? "Enter a name."
                : undefined
          }
          help={
            saved && !changed ? "Saved." : "Shown to the rest of your family."
          }
          onChange={(e) => {
            setValue(e.target.value);
            setSaved(false);
            if (isError) reset();
          }}
        />
        {changed && (
          <Button
            type="submit"
            variant="primary"
            block
            disabled={isPending || !next}
          >
            {isPending ? "Saving…" : "Save name"}
          </Button>
        )}
      </Card>
    </form>
  );
}

/** Ask for a link that confirms the person's email address. */
function ConfirmEmailCard({ email }: { email: string }) {
  const { sendConfirmation, isPending, isSuccess, error } =
    useSendConfirmation();
  return (
    <Card style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <p>
        Confirm your email address so we can send you a link if you forget your
        password.
      </p>
      {isSuccess ? (
        <Notice tone="success">
          We&apos;ve sent a link to {email}. It works for 24 hours.
        </Notice>
      ) : (
        <>
          {error && (
            <Notice tone="danger">
              {error.message || "We couldn't send the link. Try again."}
            </Notice>
          )}
          <Button block disabled={isPending} onClick={sendConfirmation}>
            {isPending ? "Sending…" : "Send confirmation link"}
          </Button>
        </>
      )}
    </Card>
  );
}

/** Who is signed in, how they sign in, and the way out. */
export function Account() {
  const { user, logout } = useAuth();
  const { data: config } = useAuthConfig();
  const methods = user?.sign_in_methods ?? [];
  // Confirmation only matters for emailed password resets, so it is shown
  // only where those exist: email is set up, and the person has a password.
  const showConfirmation =
    config?.password_reset_email === true && methods.includes("password");
  const confirmed = user?.email_verified === true;
  return (
    <Page narrow>
      <Link className="fa-back" to="/settings">
        <Icon name="chevron-right" size={16} />
        Settings
      </Link>
      <h1 className="fa-h1">Your account</h1>
      {user && (
        <>
          <NameForm key={user.name} name={user.name} />
          <SectionLabel>Signing in</SectionLabel>
          <List>
            <KeyValueRow label="Email">{user.email}</KeyValueRow>
            {methods.length > 0 && (
              <KeyValueRow label="You sign in with">
                {methods.map((m) => METHOD_NAMES[m] ?? m).join(", ")}
              </KeyValueRow>
            )}
            {showConfirmation && (
              <KeyValueRow label="Email confirmed">
                {confirmed ? "Yes" : "Not yet"}
              </KeyValueRow>
            )}
          </List>
          {showConfirmation && !confirmed && (
            <ConfirmEmailCard email={user.email} />
          )}
        </>
      )}
      <Button block onClick={logout}>
        Sign out
      </Button>
    </Page>
  );
}
