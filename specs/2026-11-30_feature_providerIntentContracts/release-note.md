# Release note draft: WS8b-1 (provider intent contracts, P4–P7)

Paste this into the GitHub release that first ships P4–P7. Publishing a
release deploys production, so the release itself is an owner action.

---

**Parental controls: safer saving**

We reworked how HowdyBox saves your parental-control settings to your phone
service. Most families will notice nothing. A few things now work better:

- **If turning parental controls on fails partway, the phone keeps
  ringing.** Controls show **off**, the phone rings for everyone as before,
  and trying again reuses the same voicemail box instead of making another.
- **A voicemail box you choose when turning controls back on is now the one
  used.**
- **Removing a contact that is already gone from your phone service no
  longer shows an error.**
- **Ringing hours repair themselves after an earlier failed save.** Adding,
  removing or changing a contact rebuilds ringing hours that a failed save
  left incomplete, so that contact no longer rings at any hour.

**For self-hosters.** No configuration or database change is needed.
- The parental-controls sync endpoint
  (`POST /api/diagnostics/remediate/parental-controls-sync`) now also
  re-applies the international-calling lock. That costs two more VoIP.ms
  API calls per sync.
- A sync for a line VoIP.ms no longer lists now reports a failure instead
  of a partial success.
