import { useState } from "react";
import {
  Button,
  CopyButton,
  Field,
  KeyValueRow,
  List,
  Notice,
} from "../../components/ui";
import { useEditionContext } from "../../hooks/useEditionContext";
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

  // A household whose service is provided for it is never shown the
  // carrier's servers by name: it picks a place, and that is all it sees.
  const { isDedicatedTenancy, lineCredentialsManaged } = useEditionContext();

  const [friendlyName, setFriendlyName] = useState("");
  const [popServer, setPopServer] = useState("");

  // What the select shows is what is sent. A default that is not one of the
  // servers on offer cannot be shown, so it is not sent either: the choice
  // starts on the recommended server, or the first.
  const wanted = popServer || defaultServer;
  const selectedServer = servers.some((s) => s.hostname === wanted)
    ? wanted
    : ((servers.find((s) => s.recommended) ?? servers[0])?.hostname ?? "");

  async function handleCreate() {
    resetCreate();
    try {
      await createSubAccount({
        friendlyName: friendlyName.trim() || undefined,
        popServer: selectedServer || undefined,
      });
    } catch {
      // The hook reports the failure as createError.
    }
  }

  if (subAccountResult && lineCredentialsManaged) {
    return (
      <>
        <h1 className="fa-h1-lg">Your phone line is ready</h1>
        <p className="fa-lead">There is nothing to write down.</p>
      </>
    );
  }

  if (subAccountResult) {
    const details = [
      ["Line username", subAccountResult.sip_username ?? ""],
      ["Line password", subAccountResult.sip_password ?? ""],
      ...(isDedicatedTenancy
        ? [["Carrier server", subAccountResult.pop_server ?? ""]]
        : []),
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
        value={friendlyName}
        maxLength={60}
        onChange={(e) => setFriendlyName(e.target.value)}
        help="What your family calls this phone, for example Kids' phone. You can change it later in Settings."
      />

      {isDedicatedTenancy ? (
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
      ) : (
        // The choice still matters (the nearest place sounds best), so it is
        // kept, by place name only. The option values are positions in the
        // list, so no server name reaches the page.
        <SelectField
          label="Nearest city"
          value={String(
            servers.findIndex((s) => s.hostname === selectedServer),
          )}
          onChange={(e) =>
            setPopServer(servers[Number(e.target.value)]?.hostname ?? "")
          }
          disabled={isLoadingServers}
          help="Pick the place nearest your home. Calls usually sound best that way."
        >
          {servers.map((s, index) => (
            <option key={s.hostname} value={index}>
              {s.name}
              {s.recommended ? " (recommended)" : ""}
            </option>
          ))}
        </SelectField>
      )}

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
