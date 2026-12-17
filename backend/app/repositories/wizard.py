import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.models.wizard import WizardPath, WizardSession, WizardStep

# step_data key holding a number order that is not confirmed yet.
PENDING_DID_ORDER_KEY = "pending_did_order"
# step_data key holding the line being created, until it is created and set up.
PENDING_SUB_ACCOUNT_KEY = "pending_sub_account"
# step_data key set from a number's purchase until the provider has it as the
# line's caller ID.
PENDING_CALLER_ID_KEY = "pending_caller_id"


class WizardRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_active_session(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> WizardSession | None:
        """The user's active session **in this household** (never another's)."""
        stmt = select(WizardSession).where(
            WizardSession.user_id == user_id,
            WizardSession.account_id == account_id,
            WizardSession.is_active.is_(True),  # type: ignore[union-attr]
        )
        return self._session.exec(stmt).first()

    def get_last_session(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> WizardSession | None:
        """The user's newest session in this household, active or not."""
        stmt = (
            select(WizardSession)
            .where(
                WizardSession.user_id == user_id,
                WizardSession.account_id == account_id,
            )
            .order_by(WizardSession.created_at.desc())  # type: ignore[attr-defined]
        )
        return self._session.exec(stmt).first()

    def create_session(
        self, user_id: uuid.UUID, account_id: uuid.UUID, path: WizardPath
    ) -> WizardSession:
        wizard_session = WizardSession(
            user_id=user_id,
            account_id=account_id,
            path=path,
        )
        self._session.add(wizard_session)
        self._session.flush()
        return wizard_session

    def deactivate_user_sessions(self, user_id: uuid.UUID) -> None:
        """Deactivate every active session of ``user_id`` (any household) —
        called when the user's membership changes."""
        stmt = select(WizardSession).where(
            WizardSession.user_id == user_id,
            WizardSession.is_active.is_(True),  # type: ignore[union-attr]
        )
        now = datetime.now(UTC)
        for wizard_session in self._session.exec(stmt).all():
            wizard_session.is_active = False
            wizard_session.updated_at = now
            self._session.add(wizard_session)
        self._session.flush()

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
        wizard_session = self._latest(session_id)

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

    def set_pending_did_order(
        self,
        session_id: uuid.UUID,
        did: str | None,
        *,
        billing_type: str | None = None,
        friendly_name: str | None = None,
    ) -> None:
        """Record (or clear, with ``None``) a number order that is not
        confirmed yet, and when it was placed, so nothing is ordered again
        before provider state has been read.

        ``billing_type`` and ``friendly_name`` record what the order was placed
        with, so adopting it later records *that* order, not a newer request.
        """
        wizard_session = self._latest(session_id)
        current_data = dict(wizard_session.step_data or {})
        if did is None:
            current_data.pop(PENDING_DID_ORDER_KEY, None)
        else:
            pending = {"did": did, "ordered_at": datetime.now(UTC).isoformat()}
            if billing_type is not None:
                pending["billing_type"] = billing_type
            if friendly_name is not None:
                pending["friendly_name"] = friendly_name
            current_data[PENDING_DID_ORDER_KEY] = pending
        wizard_session.step_data = current_data
        wizard_session.updated_at = datetime.now(UTC)
        self._session.add(wizard_session)
        self._session.flush()

    def set_pending_sub_account(
        self, session_id: uuid.UUID, pending: dict[str, str] | None
    ) -> None:
        """Record (or clear, with ``None``) the line being created: its
        ``username`` and ``encrypted_password``. An attempt that stops part way
        is then carried on by the next one, not started over with another
        line."""
        wizard_session = self._latest(session_id)
        current_data = dict(wizard_session.step_data or {})
        if pending is None:
            current_data.pop(PENDING_SUB_ACCOUNT_KEY, None)
        else:
            current_data[PENDING_SUB_ACCOUNT_KEY] = pending
        wizard_session.step_data = current_data
        wizard_session.updated_at = datetime.now(UTC)
        self._session.add(wizard_session)
        self._session.flush()

    def set_pending_caller_id(self, session_id: uuid.UUID, did: str | None) -> None:
        """Record (or clear, with ``None``) the number that still has to be
        saved as the line's caller ID."""
        wizard_session = self._latest(session_id)
        current_data = dict(wizard_session.step_data or {})
        if did is None:
            current_data.pop(PENDING_CALLER_ID_KEY, None)
        else:
            current_data[PENDING_CALLER_ID_KEY] = did
        wizard_session.step_data = current_data
        self._session.add(wizard_session)
        self._session.flush()

    def _latest(self, session_id: uuid.UUID) -> WizardSession:
        """The session as it is now, locked until the commit. ``step_data`` is
        written whole, and the caller ID is saved beside the person's own
        requests: writing back an older copy would undo what another did."""
        stmt = (
            select(WizardSession)
            .where(WizardSession.id == session_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self._session.exec(stmt).one()

    def update_phone_id(self, session_id: uuid.UUID, phone_id: uuid.UUID) -> None:
        stmt = select(WizardSession).where(WizardSession.id == session_id)
        wizard_session = self._session.exec(stmt).one()
        wizard_session.phone_id = phone_id
        wizard_session.updated_at = datetime.now(UTC)
        self._session.add(wizard_session)
        self._session.flush()
