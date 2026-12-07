import { useId, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Notice } from "../../components/ui/Notice";
import {
  useEnableControls,
  useVoicemails,
} from "../../hooks/useParentalControls";

/** Shown for a phone whose controls have never been turned on. */
export function TurnOnControls({ did }: { did: string }) {
  const { enable, isPending, error } = useEnableControls(did);
  const { data: voicemails, isLoading } = useVoicemails();
  const [voicemailId, setVoicemailId] = useState("");
  const selectId = useId();

  return (
    <Card className="fa-stack">
      <h2 className="fa-h2" style={{ margin: 0 }}>
        Turn on controls for this phone
      </h2>
      <p className="hb-muted" style={{ margin: 0 }}>
        Controls let you choose who can call and when the phone rings. They are
        not on yet for this phone.
      </p>
      <div className="hb-field">
        <label htmlFor={selectId}>Voicemail box</label>
        <select
          id={selectId}
          className="hb-input"
          value={voicemailId}
          disabled={isLoading}
          aria-describedby={`${selectId}-help`}
          onChange={(e) => setVoicemailId(e.target.value)}
        >
          <option value="">Choose for me</option>
          {voicemails?.map((v) => (
            <option key={v.mailbox} value={v.mailbox}>
              {v.name} ({v.mailbox})
            </option>
          ))}
        </select>
        <p id={`${selectId}-help`} className="hb-field-help">
          Where callers leave a message when the phone does not ring.
        </p>
      </div>
      {error && (
        <Notice tone="danger" title="We couldn't turn on controls.">
          If you have more than one voicemail box, choose one above, then try
          again.
        </Notice>
      )}
      <Button
        variant="primary"
        block
        disabled={isPending}
        onClick={() => enable({ voicemail_id: voicemailId || undefined })}
      >
        {isPending ? "Turning on…" : "Turn on controls"}
      </Button>
    </Card>
  );
}
