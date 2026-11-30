import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.models.wizard import WizardPath, WizardSession, WizardStep

# step_data key holding a number order whose outcome was never confirmed.
PENDING_DID_ORDER_KEY = "pending_did_order"


class WizardRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_active_session(self, user_id: uuid.UUID) -> WizardSession | None:
        stmt = select(WizardSession).where(
            WizardSession.user_id == user_id,
            WizardSession.is_active.is_(True),  # type: ignore[union-attr]
        )
        return self._session.exec(stmt).first()

    def create_session(self, user_id: uuid.UUID, path: WizardPath) -> WizardSession:
        wizard_session = WizardSession(
            user_id=user_id,
            path=path,
        )
        self._session.add(wizard_session)
        self._session.flush()
        return wizard_session

    def deactivate_session(self, session_id: uuid.UUID) -> None:
        stmt = select(WizardSession).where(WizardSession.id == session_id)
        wizard_session = self._session.exec(stmt).one()
        wizard_session.is_active = False
        wizard_session.updated_at = datetime.now(UTC)
        self._session.add(wizard_session)
        self._session.flush()

    def advance_step(
        self,
        session_id: uuid.UUID,
        completed_step: WizardStep,
        step_data: dict | None = None,
    ) -> WizardSession:
        stmt = select(WizardSession).where(WizardSession.id == session_id)
        wizard_session = self._session.exec(stmt).one()

        if step_data is not None:
            current_data = dict(wizard_session.step_data or {})
            current_data[completed_step.value] = step_data
            wizard_session.step_data = current_data

        wizard_session.updated_at = datetime.now(UTC)
        self._session.add(wizard_session)
        self._session.flush()
        return wizard_session

    def set_current_step(
        self, session_id: uuid.UUID, step: WizardStep
    ) -> WizardSession:
        stmt = select(WizardSession).where(WizardSession.id == session_id)
        wizard_session = self._session.exec(stmt).one()
        wizard_session.current_step = step
        wizard_session.updated_at = datetime.now(UTC)
        self._session.add(wizard_session)
        self._session.flush()
        return wizard_session

    def set_pending_did_order(self, session_id: uuid.UUID, did: str | None) -> None:
        """Record (or clear, with ``None``) a number order whose outcome is
        unconfirmed, so the next purchase attempt reads provider state before
        ordering again."""
        stmt = select(WizardSession).where(WizardSession.id == session_id)
        wizard_session = self._session.exec(stmt).one()
        current_data = dict(wizard_session.step_data or {})
        if did is None:
            current_data.pop(PENDING_DID_ORDER_KEY, None)
        else:
            current_data[PENDING_DID_ORDER_KEY] = {"did": did}
        wizard_session.step_data = current_data
        wizard_session.updated_at = datetime.now(UTC)
        self._session.add(wizard_session)
        self._session.flush()

    def update_phone_id(self, session_id: uuid.UUID, phone_id: uuid.UUID) -> None:
        stmt = select(WizardSession).where(WizardSession.id == session_id)
        wizard_session = self._session.exec(stmt).one()
        wizard_session.phone_id = phone_id
        wizard_session.updated_at = datetime.now(UTC)
        self._session.add(wizard_session)
        self._session.flush()
