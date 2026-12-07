import { useState } from "react";
import {
  Button,
  CopyButton,
  Field,
  KeyValueRow,
  List,
  Notice,
} from "../../components/ui";
import { useWizardSubAccount } from "../../hooks/useWizardSubAccount";
import { SelectField } from "./parts";

export function SubAccountStep() {
  const {
    servers,
    defaultServer,
    isLoadingServers,
    createSubAccount,
    isCreating,
    subAccountResult,
    createError,
    resetCreate,
  } = useWizardSubAccount();

  const [username, setUsername] = useState("");
  const [popServer, setPopServer] = useState("");

  const selectedServer = popServer || defaultServer;

  async function handleCreate() {
    resetCreate();
    try {
      await createSubAccount({
        username: username || undefined,
        popServer: selectedServer || undefined,
      });
    } catch {
      // The hook reports the failure as createError.
    }
  }

  if (subAccountResult) {
    const details = [
      ["Line username", subAccountResult.sip_username],
      ["Line password", subAccountResult.sip_password],
      ["Carrier server", subAccountResult.pop_server],
    ];
    return (
      <>
        <h1 className="fa-h1-lg">Your phone line is ready</h1>
        <p className="fa-lead">
          These are the details your adapter uses to connect to the line.
        </p>
        <List>
          {details.map(([label, value]) => (
            <KeyValueRow
              key={label}
              label={label}
              trailing={
                <CopyButton
                  value={value}
                  label={`Copy ${label.toLowerCase()}`}
                />
              }
            >
              <span className="hb-mono">{value}</span>
            </KeyValueRow>
          ))}
        </List>
        <Notice tone="warning" title="Save this password">
          You&apos;ll need it soon, when you enter the settings in your adapter.
        </Notice>
      </>
    );
  }

  return (
    <>
      <h1 className="fa-h1-lg">Create the phone line</h1>
      <p className="fa-lead">
        A phone line is what connects your adapter to your phone carrier. Each
        phone gets its own.
      </p>

      <Field
        label="Phone name (optional)"
        value={username}
        onChange={(e) => setUsername(e.target.value)}
        help="Used as the line's username, for example kids-phone. Leave it blank and we'll make one up."
      />

      <SelectField
        label="Carrier server"
        value={selectedServer}
        onChange={(e) => setPopServer(e.target.value)}
        disabled={isLoadingServers}
        help="The carrier's server your adapter connects to. The one nearest your home usually sounds best."
      >
        {servers.map((s) => (
          <option key={s.hostname} value={s.hostname}>
            {s.name} ({s.hostname}){s.recommended ? " (recommended)" : ""}
          </option>
        ))}
      </SelectField>

      {createError && (
        <Notice tone="danger" title="We couldn't create the phone line">
          {createError.message}
          <span style={{ display: "block" }}>Try again in a moment.</span>
        </Notice>
      )}

      <Button
        variant="primary"
        block
        onClick={handleCreate}
        disabled={isCreating}
      >
        {isCreating ? "Creating…" : "Create phone line"}
      </Button>
    </>
  );
}
