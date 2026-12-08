import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlmodel import Session
from starlette.requests import Request

from app.db import get_session
from app.dependencies import get_current_account_id, get_current_user_id
from app.email import send_notice
from app.models.account import (
    AlreadyMemberError,
    HouseholdTransferNotSupportedError,
    IncomingInvitationItem,
    InvitationAlreadyPendingError,
    InvitationListItem,
    InvitationNotFoundError,
    InvitedByUser,
    InviteRequest,
    InviteResponse,
    LastMemberError,
    MemberNotFoundError,
    MemberResponse,
    SelfInviteError,
    SelfRemoveError,
    TooManyInvitationsError,
)
from app.models.password_reset import (
    CreateResetLinkRequest,
    IssuerPasswordError,
    NoPasswordToResetError,
    ResetLinkResponse,
    SelfResetLinkError,
)
from app.models.user import PasswordAuthDisabledError
from app.rate_limit import limiter
from app.services.account_service import AccountService
from app.services.password_reset import (
    PasswordResetService,
    TooManyPasswordAttemptsError,
)

router = APIRouter(prefix="/api/account", tags=["account"])


@router.post(
    "/invitations",
    response_model=InviteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_invitation(
    body: InviteRequest,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> InviteResponse:
    svc = AccountService(session)
    try:
        invitation = svc.invite_member(account_id, user_id, body.email)
    except SelfInviteError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="You cannot invite yourself",
        ) from exc
    except AlreadyMemberError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="User is already a member of this account",
        ) from exc
    except InvitationAlreadyPendingError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="An invitation is already pending for this email",
        ) from exc
    except TooManyInvitationsError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum pending invitations reached",
        ) from exc
    return InviteResponse(
        id=str(invitation.id),
        email=invitation.email,
        status=invitation.status,
        created_at=invitation.created_at.isoformat(),
    )


@router.get(
    "/invitations",
    response_model=list[InvitationListItem],
)
def list_invitations(
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[InvitationListItem]:
    svc = AccountService(session)
    invitations = svc.get_invitations(account_id)
    return [
        InvitationListItem(
            id=str(inv.id),
            email=inv.email,
            status=inv.status,
            invited_by=InvitedByUser(
                id=inviter_id,
                name=inviter_name,
            ),
            created_at=inv.created_at.isoformat(),
        )
        for inv, inviter_id, inviter_name in invitations
    ]


# NOTE: /incoming must be registered before /{invitation_id} so FastAPI
# doesn't try to parse "incoming" as a UUID path parameter.
@router.get(
    "/invitations/incoming",
    response_model=list[IncomingInvitationItem],
)
def list_incoming_invitations(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),  # noqa: B008
) -> list[IncomingInvitationItem]:
    svc = AccountService(session)
    items = svc.get_incoming_invitations(user_id)
    return [
        IncomingInvitationItem(
            id=str(item.invitation.id),
            account_name=(item.account.name if item.account else "Unknown"),
            invited_by=InvitedByUser(
                id=item.inviter_id,
                name=item.inviter_name,
            ),
            created_at=item.invitation.created_at.isoformat(),
            your_phone_count=item.your_phone_count,
            your_account_name=item.your_account_name,
        )
        for item in items
    ]


@router.delete(
    "/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def cancel_invitation(
    invitation_id: uuid.UUID,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> None:
    svc = AccountService(session)
    try:
        svc.cancel_invitation(account_id, invitation_id)
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        ) from exc


@router.post(
    "/invitations/{invitation_id}/accept",
    status_code=status.HTTP_204_NO_CONTENT,
)
def accept_invitation(
    invitation_id: uuid.UUID,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),  # noqa: B008
) -> None:
    svc = AccountService(session)
    try:
        svc.accept_invitation(invitation_id, user_id)
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        ) from exc
    except HouseholdTransferNotSupportedError as exc:
        # The contract is the status code and the error type, not the wording.
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=(
                "You're the only member of your current household, so you "
                "can't leave it to join another. Invite someone else to your "
                "household first, or decline this invitation."
            ),
        ) from exc


@router.post(
    "/invitations/{invitation_id}/decline",
    status_code=status.HTTP_204_NO_CONTENT,
)
def decline_invitation(
    invitation_id: uuid.UUID,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),  # noqa: B008
) -> None:
    svc = AccountService(session)
    try:
        svc.decline_invitation(invitation_id, user_id)
    except InvitationNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        ) from exc


@router.get("/members", response_model=list[MemberResponse])
def list_members(
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[MemberResponse]:
    svc = AccountService(session)
    members = svc.get_members_with_sign_in(account_id)
    return [
        MemberResponse(
            id=str(user.id),
            email=user.email,
            name=user.name,
            avatar_url=user.avatar_url or "",
            joined_at=membership.joined_at.isoformat(),
            sign_in_methods=methods,
        )
        for membership, user, methods in members
    ]


@router.post(
    "/members/{target_user_id}/password-reset-link",
    response_model=ResetLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("5/minute")
def create_password_reset_link(
    request: Request,
    target_user_id: uuid.UUID,
    body: CreateResetLinkRequest,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),  # noqa: B008
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ResetLinkResponse:
    """A one-time link that lets another member of this household choose a
    new password. The issuer confirms their own password first. Shown once;
    HowdyBox doesn't send it (it may tell the member a link was made)."""
    svc = PasswordResetService(session)
    try:
        link = svc.create_member_link(
            account_id, user_id, target_user_id, body.password
        )
    except SelfResetLinkError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="You can't make a reset link for yourself",
        ) from exc
    except TooManyPasswordAttemptsError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many tries. Wait a few minutes, then try again.",
        ) from exc
    except IssuerPasswordError as exc:
        detail = (
            "We couldn't confirm your password."
            if exc.has_password
            else (
                "Only members who sign in with a password can make reset "
                "links. Ask a member who does."
            )
        )
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=detail) from exc
    except MemberNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Member not found",
        ) from exc
    except NoPasswordToResetError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="This member signs in with Google or Facebook, not a password",
        ) from exc
    except PasswordAuthDisabledError as exc:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Password authentication is disabled",
        ) from exc
    for notice in svc.notices:
        background_tasks.add_task(send_notice, notice)
    return ResetLinkResponse(url=link.url, expires_at=link.expires_at.isoformat())


@router.delete(
    "/members/{target_user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_member(
    target_user_id: uuid.UUID,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),  # noqa: B008
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> None:
    svc = AccountService(session)
    try:
        svc.remove_member(account_id, target_user_id, user_id)
    except SelfRemoveError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove yourself from the account",
        ) from exc
    except MemberNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Member not found",
        ) from exc
    except LastMemberError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Cannot remove the last member of an account",
        ) from exc
