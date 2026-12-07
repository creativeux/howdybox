import { Link } from "react-router-dom";
import { Page } from "../../components/shell/AppShell";
import { Button } from "../../components/ui/Button";
import { Icon } from "../../components/ui/Icon";
import { KeyValueRow, List } from "../../components/ui/ListRow";
import { useAuth } from "../../hooks/useAuth";

/** Who is signed in, and the way out. */
export function Account() {
  const { user, logout } = useAuth();
  return (
    <Page narrow>
      <Link className="fa-back" to="/settings">
        <Icon name="chevron-right" size={16} />
        Settings
      </Link>
      <h1 className="fa-h1">Your account</h1>
      {user && (
        <List>
          <KeyValueRow label="Name">{user.name}</KeyValueRow>
          <KeyValueRow label="Email">{user.email}</KeyValueRow>
        </List>
      )}
      <Button block onClick={logout}>
        Sign out
      </Button>
    </Page>
  );
}
