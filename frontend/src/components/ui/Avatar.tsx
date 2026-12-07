/** Up to two initials from a display name. */
function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
}

export interface AvatarProps {
  name: string;
  /** A picture; initials are shown when it is empty. */
  imageUrl?: string;
}

/** Decorative: the name is always shown or announced beside it. */
export function Avatar({ name, imageUrl }: AvatarProps) {
  if (imageUrl) {
    return (
      <img
        className="hb-avatar"
        src={imageUrl}
        alt=""
        style={{ objectFit: "cover" }}
      />
    );
  }
  return (
    <span className="hb-avatar" aria-hidden="true">
      {initials(name)}
    </span>
  );
}
