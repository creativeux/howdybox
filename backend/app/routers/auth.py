import logging
import uuid

import httpx
import jwt as pyjwt
from authlib.integrations.base_client.errors import OAuthError
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlmodel import Session
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from app.auth_session import session_response
from app.config import settings
from app.cookie import (
    REFRESH_COOKIE_NAME,
    clear_auth_cookie,
    clear_refresh_cookie,
)
from app.db import get_session
from app.dependencies import get_current_user_id
from app.email import send_notice
from app.jwt import decode_access_token
from app.models.email_confirmation import (
    ConfirmationRateLimitedError,
    ConfirmEmailRequest,
    EmailAlreadyConfirmedError,
    EmailConfirmationUnavailableError,
    InvalidConfirmationTokenError,
)
from app.models.password_reset import (
    CompletePasswordResetRequest,
    EmailResetUnavailableError,
    ForgotPasswordRequest,
    InvalidResetTokenError,
    ResetTokenRequest,
    ResetTokenResponse,
)
from app.models.user import (
    AuthConfigResponse,
    EmailAlreadyRegisteredError,
    InvalidAuthCodeError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    LoginRequest,
    OAuthProvider,
    PasswordAuthDisabledError,
    RegisterRequest,
    RegistrationClosedError,
    TokenExchangeRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserNotFoundError,
    UserResponse,
)
from app.oauth import oauth
from app.rate_limit import limiter
from app.services.auth import AuthService
from app.services.email_confirmation import (
    EmailConfirmationService,
    send_confirmation_detached,
)
from app.services.password_reset import (
    PasswordResetService,
    email_reset_available,
    send_email_reset_detached,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth")


def _validate_provider(provider: str) -> OAuthProvider:
    try:
        return OAuthProvider(provider)
    except ValueError as exc:
        raise HTTPException(422, detail=f"Unsupported provider: {provider}") from exc


def _get_oauth_client(provider: OAuthProvider):  # type: ignore[no-untyped-def]
    client = oauth.create_client(provider.value)
    if client is None:
        raise HTTPException(503, detail="Authentication provider not configured")
    return client


@router.get("/login/{provider}")
async def login(provider: str, request: Request) -> RedirectResponse:
    oauth_provider = _validate_provider(provider)
    client = _get_oauth_client(oauth_provider)
    redirect_uri = request.url_for("auth_callback", provider=provider)
    return await client.authorize_redirect(request, str(redirect_uri))


@router.get("/callback/{provider}", name="auth_callback")
async def callback(
    provider: str,
    request: Request,
    session: Session = Depends(get_session),
) -> RedirectResponse:
    oauth_provider = _validate_provider(provider)
    client = _get_oauth_client(oauth_provider)

    try:
        token = await client.authorize_access_token(request)
    except (OAuthError, httpx.HTTPError):
        logger.exception("OAuth token exchange failed for %s", provider)
        return RedirectResponse(f"{settings.frontend_url}/login?error=oauth_denied")

    # Extract user info
    try:
        if oauth_provider == OAuthProvider.GOOGLE:
            userinfo = token.get("userinfo", {})
            # Only a Google-verified address proves the person controls it.
            # Unverified addresses are refused outright: otherwise they could
            # claim an invitation (or an auto-link) sent to someone else.
            if userinfo.get("email") and userinfo.get("email_verified") is not True:
                return RedirectResponse(
                    f"{settings.frontend_url}/login?error=email_unverified"
                )
            email = userinfo.get("email")
            name = userinfo.get("name", "")
            avatar_url = userinfo.get("picture", "")
            provider_account_id = userinfo.get("sub", "")
        else:
            # Facebook: fetch user profile from Graph API
            resp = await client.get(
                "me", params={"fields": "id,name,email,picture.type(large)"}
            )
            profile = resp.json()
            email = profile.get("email")
            name = profile.get("name", "")
            avatar_url = profile.get("picture", {}).get("data", {}).get("url", "")
            provider_account_id = profile.get("id", "")
    except (httpx.HTTPError, KeyError, ValueError):
        logger.exception("Failed to fetch user profile from %s", provider)
        return RedirectResponse(f"{settings.frontend_url}/login?error=oauth_denied")

    if not email or not provider_account_id:
        return RedirectResponse(f"{settings.frontend_url}/login?error=email_required")

    auth_service = AuthService(session)
    try:
        _, code = auth_service.oauth_login(
            provider=oauth_provider,
            provider_account_id=provider_account_id,
            email=email,
            name=name,
            avatar_url=avatar_url,
            # Only Google asserts it; an unverified Google address never
            # gets this far (refused above). Facebook asserts nothing.
            email_verified=oauth_provider == OAuthProvider.GOOGLE,
        )
    except EmailAlreadyRegisteredError:
        return RedirectResponse(f"{settings.frontend_url}/login?error=email_taken")
    except RegistrationClosedError:
        # Nothing was committed: oauth_login commits only after the choke point.
        return RedirectResponse(
            f"{settings.frontend_url}/login?error=registration_closed"
        )

    return RedirectResponse(f"{settings.frontend_url}/auth/callback?code={code}")


def auth_config(session: Session = Depends(get_session)) -> AuthConfigResponse:
    providers: list[str] = []
    if settings.google_client_id:
        providers.append("google")
    if settings.facebook_client_id:
        providers.append("facebook")
    return AuthConfigResponse(
        password_auth_enabled=settings.password_auth_enabled,
        oauth_providers=providers,
        registration_open=AuthService(session).registration_open(),
        password_reset_email=email_reset_available(),
    )


router.add_api_route(
    "/config",
    auth_config,
    methods=["GET"],
    response_model=AuthConfigResponse,
)


@router.post("/register", response_model=TokenResponse)
@limiter.limit("5/minute")
def register(
    request: Request,
    body: RegisterRequest,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
) -> JSONResponse:
    if not settings.password_auth_enabled:
        raise HTTPException(403, detail="Password authentication is disabled")
    auth_service = AuthService(session)
    try:
        user, refresh_raw = auth_service.register_with_refresh(
            body.email, body.password, body.name
        )
    except RegistrationClosedError as exc:
        raise HTTPException(
            403,
            detail=(
                "Sign-up is by invitation only. "
                "Use the email address you were invited with."
            ),
        ) from exc
    except EmailAlreadyRegisteredError as exc:
        raise HTTPException(409, detail="Email already registered") from exc

    if email_reset_available():
        background_tasks.add_task(send_confirmation_detached, user.id)
    return session_response(user.id, refresh_raw)


@router.post("/login", response_model=TokenResponse)
@limiter.limit("5/minute")
def login_password(
    request: Request,
    body: LoginRequest,
    session: Session = Depends(get_session),
) -> JSONResponse:
    if not settings.password_auth_enabled:
        raise HTTPException(403, detail="Password authentication is disabled")
    auth_service = AuthService(session)
    try:
        user, refresh_raw = auth_service.login_with_refresh(body.email, body.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(401, detail="Invalid email or password") from exc

    return session_response(user.id, refresh_raw)


@router.post("/token", response_model=TokenResponse)
@limiter.limit("10/minute")
def exchange_token(
    request: Request,
    body: TokenExchangeRequest,
    session: Session = Depends(get_session),
) -> JSONResponse:
    auth_service = AuthService(session)
    try:
        user, refresh_raw = auth_service.exchange_code_with_refresh(body.code)
    except InvalidAuthCodeError as exc:
        raise HTTPException(
            400, detail="Invalid or expired authorization code"
        ) from exc

    return session_response(user.id, refresh_raw)


# --- Password reset ---

_INVALID_RESET_LINK = "This reset link doesn't work. It may have expired or been used."


@router.post("/password-reset/request", status_code=202)
@limiter.limit("5/minute;20/hour")
def request_password_reset(
    request: Request,
    body: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
) -> Response:
    """Email a reset link. Always 202 when email is available, whether or not
    the address has an account: the work happens after the response."""
    if not settings.password_auth_enabled:
        raise HTTPException(403, detail="Password authentication is disabled")
    if not email_reset_available():
        raise HTTPException(404, detail=str(EmailResetUnavailableError()))
    background_tasks.add_task(send_email_reset_detached, str(body.email))
    return Response(status_code=202)


@router.post("/password-reset/check", response_model=ResetTokenResponse)
@limiter.limit("10/minute")
def check_password_reset(
    request: Request,
    body: ResetTokenRequest,
    session: Session = Depends(get_session),
) -> ResetTokenResponse:
    """Whose password a reset link resets. The token is in the body, never
    the path, so it stays out of access logs."""
    try:
        email = PasswordResetService(session).check_token(body.token)
    except PasswordAuthDisabledError as exc:
        raise HTTPException(403, detail="Password authentication is disabled") from exc
    except InvalidResetTokenError as exc:
        raise HTTPException(400, detail=_INVALID_RESET_LINK) from exc
    return ResetTokenResponse(email=email)


@router.post("/password-reset/complete", response_model=TokenResponse)
@limiter.limit("5/minute")
def complete_password_reset(
    request: Request,
    body: CompletePasswordResetRequest,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
) -> JSONResponse:
    """Set the new password and sign the person in."""
    svc = PasswordResetService(session)
    try:
        user, refresh_raw = svc.complete_reset(body.token, body.password)
    except PasswordAuthDisabledError as exc:
        raise HTTPException(403, detail="Password authentication is disabled") from exc
    except InvalidResetTokenError as exc:
        raise HTTPException(400, detail=_INVALID_RESET_LINK) from exc
    for notice in svc.notices:
        background_tasks.add_task(send_notice, notice)
    return session_response(user.id, refresh_raw)


# --- Email confirmation ---

_INVALID_CONFIRM_LINK = (
    "This confirmation link doesn't work. It may have expired or been used."
)


@router.post("/email/confirmation", status_code=202)
@limiter.limit("5/minute")
def send_email_confirmation(
    request: Request,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> Response:
    """Email the signed-in person a link to confirm their address."""
    if not email_reset_available():
        raise HTTPException(404, detail=str(EmailConfirmationUnavailableError()))
    try:
        notice = EmailConfirmationService(session).prepare_confirmation(user_id)
    except UserNotFoundError as exc:
        raise HTTPException(401, detail="User account no longer exists") from exc
    except EmailAlreadyConfirmedError as exc:
        raise HTTPException(
            409, detail="Your email address is already confirmed"
        ) from exc
    except ConfirmationRateLimitedError as exc:
        raise HTTPException(
            429, detail="We've sent a few links already. Try again later."
        ) from exc
    background_tasks.add_task(send_notice, notice)
    return Response(status_code=202)


@router.post("/email/confirm", status_code=204)
@limiter.limit("10/minute")
def confirm_email(
    request: Request,
    body: ConfirmEmailRequest,
    session: Session = Depends(get_session),
) -> Response:
    """Use a confirmation link. Public: the link may be opened anywhere."""
    try:
        EmailConfirmationService(session).confirm(body.token)
    except InvalidConfirmationTokenError as exc:
        raise HTTPException(400, detail=_INVALID_CONFIRM_LINK) from exc
    return Response(status_code=204)


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit("30/minute")
def refresh_token(
    request: Request,
    session: Session = Depends(get_session),
) -> JSONResponse:
    raw_token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(401, detail="No refresh token")
    auth_service = AuthService(session)
    try:
        user, new_raw = auth_service.rotate_refresh_token(raw_token)
    except InvalidRefreshTokenError as exc:
        raise HTTPException(401, detail="Invalid or expired refresh token") from exc

    return session_response(user.id, new_raw)


@router.get("/me", response_model=UserResponse)
@limiter.limit("30/minute")
def get_me(
    request: Request,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> UserResponse:
    auth_service = AuthService(session)
    try:
        return auth_service.get_user_profile(user_id)
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=401,
            detail="User account no longer exists",
        ) from exc


@router.patch("/me", response_model=UserResponse)
@limiter.limit("10/minute")
def update_me(
    request: Request,
    body: UpdateProfileRequest,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> UserResponse:
    try:
        return AuthService(session).update_profile(user_id, body.name)
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=401,
            detail="User account no longer exists",
        ) from exc


@router.post("/logout", status_code=204)
@limiter.limit("10/minute")
def logout(
    request: Request,
    session: Session = Depends(get_session),
) -> Response:
    response = Response(status_code=204)
    clear_auth_cookie(response)
    clear_refresh_cookie(response)

    # Best-effort: revoke all refresh tokens if user is authenticated
    token = request.cookies.get("access_token")
    if token:
        try:
            payload = decode_access_token(token)
            user_id = uuid.UUID(payload["sub"])
            auth_service = AuthService(session)
            auth_service.revoke_user_refresh_tokens(user_id)
        except (pyjwt.InvalidTokenError, KeyError, ValueError):
            pass  # Token already invalid — nothing to revoke
        except Exception:
            logger.warning(
                "Failed to revoke refresh tokens during logout",
                exc_info=True,
            )
    return response
