import { useState } from "react";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { CopyButton } from "../../../components/ui/CopyButton";
import { List } from "../../../components/ui/ListRow";
import { Notice } from "../../../components/ui/Notice";
import { useAdapterSettings } from "../../../hooks/usePhoneSettings";
import { ataSettings } from "../../wizard/ataSettings";

/**
 * The values to enter in the phone's adapter, for when it has been reset or
 * replaced. They include the line password, so they stay hidden until asked
 * for and are fetched fresh each time.
 */
export function AdapterSettings({ did }: { did: string }) {
  const [shown, setShown] = useState(false);
  const settings = useAdapterSettings(did, shown);

  if (!shown) {
    return (
      <>
        <Button block onClick={() => setShown(true)}>
          Show adapter settings
        </Button>
        <p className="fa-small">
          For a reset or replaced adapter. They include the line password, so
          show them only when no one is looking over your shoulder.
        </p>
      </>
    );
  }

  if (settings.isLoading) {
    return (
      <Card>
        <p className="hb-muted" role="status">
          Loading the settings…
        </p>
      </Card>
    );
  }

  if (!settings.data && !settings.notStored) {
    return (
      <Notice
        tone="danger"
        title="We couldn't load the adapter settings."
        action={<Button onClick={settings.retry}>Try again</Button>}
      >
        Nothing is wrong with the phone itself. If this keeps happening, the
        settings are also shown at the end of setup.
      </Notice>
    );
  }

  if (!settings.data) {
    return (
      <Notice
        tone="info"
        title="No adapter settings are stored for this phone."
      >
        This phone wasn&apos;t set up through HowdyBox, so its settings live
        with your phone carrier. Running setup again creates new ones.
      </Notice>
    );
  }

  return (
    <>
      <List>
        {ataSettings(settings.data).map((row) => (
          <div className="fa-kv" key={row.label}>
            <span style={{ minWidth: 0 }}>
              <span className="fa-small" style={{ display: "block" }}>
                {row.label}
              </span>
              <span className="hb-mono" style={{ overflowWrap: "anywhere" }}>
                {row.value}
              </span>
            </span>
            <CopyButton value={row.value} label={`Copy ${row.label}`} />
          </div>
        ))}
      </List>
      <Button
        block
        onClick={() => {
          setShown(false);
          settings.forget();
        }}
      >
        Hide adapter settings
      </Button>
    </>
  );
}
