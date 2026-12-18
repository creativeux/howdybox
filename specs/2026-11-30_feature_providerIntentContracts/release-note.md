# Release note draft: WS8b-1 (provider intent contracts, P4–P7)

Paste into the GitHub release that first ships P4–P7. Production deploys on
release, so the release itself is an owner action.

---

**Parental controls: more reliable changes**

Behind the scenes, parental controls now talk to the phone provider through
a new provider-neutral contract. Most families will notice nothing. A few
things now work better:

- **A lost international-calling lock comes back on a sync.** "Fix it"
  from the diagnostics page now re-applies the lock along with the rest of
  the settings.
- **A failed first setup leaves the phone ringing.** If turning parental
  controls on fails partway, controls show **off** and the phone rings for
  everyone, as it did before. Trying again reuses the same voicemail box
  instead of making another one.
- **A chosen voicemail box takes effect when controls are turned back on.**
- **Removing a contact that is already gone at the provider no longer
  shows an error.**
- **Ringing hours recover after an earlier failure.** Adding, removing or
  changing a contact rebuilds ringing hours that a failed save left
  incomplete, instead of letting that contact ring at any hour.

For self-hosters: no configuration or database change is needed. A sync
now makes two more VoIP.ms API calls (reading and saving the line's
settings to re-apply the lock).
