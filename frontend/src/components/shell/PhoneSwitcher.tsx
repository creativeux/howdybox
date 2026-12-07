import { useSelectedPhone } from "../../hooks/useSelectedPhone";
import { formatPhoneNumber, phoneName } from "../../utils/phone";
import { Icon } from "../ui/Icon";
import { IconDisc } from "../ui/ListRow";
import { Menu } from "../ui/Menu";
import { StatusBadge } from "../ui/StatusBadge";

/**
 * Chooses which phone the app shows. Renders nothing for a household with
 * one phone: there is nothing to choose.
 */
export function PhoneSwitcher() {
  const { dids, selectedDid, setSelectedDid } = useSelectedPhone();
  if (dids.length < 2) return null;

  const isNamed = (did: { friendly_name?: string; description: string }) =>
    Boolean(did.friendly_name || did.description);
  const nameOf = (did: (typeof dids)[number]) =>
    isNamed(did) ? phoneName(did) : formatPhoneNumber(did.did);
  const selected = dids.find((d) => d.did === selectedDid) ?? dids[0];

  return (
    <Menu
      label="Choose a phone"
      role="listbox"
      align="start"
      triggerClassName="fa-switcher"
      trigger={
        <>
          <span>{nameOf(selected)}</span>
          <Icon name="chevron-down" size={16} />
        </>
      }
    >
      {(close) =>
        dids.map((did) => {
          const isSelected = did.did === selected.did;
          return (
            <button
              key={did.did}
              type="button"
              role="option"
              aria-selected={isSelected}
              onClick={() => {
                setSelectedDid(did.did);
                close();
              }}
            >
              <IconDisc>
                <Icon name="dial" />
              </IconDisc>
              <span style={{ flex: 1, minWidth: 0 }}>
                <span style={{ display: "block" }}>{nameOf(did)}</span>
                {isNamed(did) && (
                  <span className="hb-mono fa-small">
                    {formatPhoneNumber(did.did)}
                  </span>
                )}
              </span>
              {isSelected && <StatusBadge tone="success">Showing</StatusBadge>}
            </button>
          );
        })
      }
    </Menu>
  );
}
