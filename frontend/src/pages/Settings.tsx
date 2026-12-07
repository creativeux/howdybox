import { Page } from "../components/shell/AppShell";
import { List, ListRow } from "../components/ui/ListRow";
import { useEditionContext } from "../hooks/useEditionContext";

/** Everything that is not Home, Calls or Controls. */
export function Settings() {
  const { isDedicatedTenancy } = useEditionContext();
  return (
    <Page narrow>
      <h1 className="fa-h1">Settings</h1>
      <List>
        <ListRow
          to="/settings/family"
          title="Family"
          subtitle="Members and invitations"
        />
        <ListRow
          to="/setup"
          title="Set up a phone"
          subtitle="Add a phone, or pick up where you left off"
        />
        {isDedicatedTenancy && (
          <ListRow
            to="/settings/help/advanced"
            title="Advanced troubleshooting"
            subtitle="Full diagnostics for this phone and its carrier account"
          />
        )}
      </List>
    </Page>
  );
}
