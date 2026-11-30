"""Read-only contact directory service.

A lightweight, provider-free service for looking up contact display names by
phone number — used to annotate the call log. Kept separate from
``ParentalControlsService`` (which requires a VoIP.ms provider it wouldn't use
here) so callers like the CDR router depend only on a service, never on a
repository directly.
"""

import uuid

from sqlmodel import Session

from app.repositories.parental_controls import ParentalControlsRepository


class ContactDirectoryService:
    def __init__(self, session: Session, account_id: uuid.UUID) -> None:
        self._repo = ParentalControlsRepository(session, account_id)

    def contact_name_map(self, did: str) -> dict[str, str]:
        """Map of phone match-key → contact display name for a DID's contacts."""
        return self._repo.contact_name_map(did)
