import { Card } from "../../components/ui/Card";
import { Switch, type SwitchProps } from "../../components/ui/Switch";

/** A single switch in its own card. */
export function SwitchCard(props: SwitchProps) {
  return (
    <Card style={{ padding: "8px 20px" }}>
      <Switch {...props} />
    </Card>
  );
}
