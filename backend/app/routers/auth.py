import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlmodel import Session
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from app.config import settings
from app.cookie import clear_auth_cookie, set_auth_cookie
from app.db import get_session
from app.dependencies import get_current_user_id
from app.jwt import ACCESS_TOKEN_EXPIRE_HOURS, create_access_token
from app.models.user import (
    AuthConfigResponse,
    EmailAlreadyRegisteredError,
    InvalidAuthCodeError,
    InvalidCredentialsError,
    LoginRequest,
    OAuthProvider,
    RegisterRequest,
    TokenExchangeRequest,
    TokenResponse,
    UserNotFoundError,
    UserResponse,
)
from app.oauth import oauth
from app.services.auth import AuthService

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


def _token_response(token: str) -> JSONResponse:
    """Build a JSON response with the token set as an httpOnly cookie."""
    body = TokenResponse(expires_in=ACCESS_TOKEN_EXPIRE_HOURS * 3600)
    response = JSONResponse(content=body.model_dump())
    set_auth_cookie(response, token)
    return response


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
    except Exception:
        logger.exception("OAuth token exchange failed for %s", provider)
        return RedirectResponse(f"{settings.frontend_url}/login?error=oauth_denied")

    # Extract user info
    if oauth_provider == OAuthProvider.GOOGLE:
        userinfo = token.get("userinfo", {})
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

    if not email:
        return RedirectResponse(f"{settings.frontend_url}/login?error=email_required")

    auth_service = AuthService(session)
    try:
        user = auth_service.authenticate(
            provider=oauth_provider,
            provider_account_id=provider_account_id,
            email=email,
            name=name,
            avatar_url=avatar_url,
        )
    except EmailAlreadyRegisteredError:
        return RedirectResponse(f"{settings.frontend_url}/login?error=email_taken")

    code = auth_service.create_auth_code(user.id)
    session.commit()

    return RedirectResponse(f"{settings.frontend_url}/auth/callback?code={code}")


@router.get("/config", response_model=AuthConfigResponse)
async def auth_config() -> AuthConfigResponse:
    providers: list[str] = []
    if settings.google_client_id:
        providers.append("google")
    if settings.facebook_client_id:
        providers.append("facebook")
    return AuthConfigResponse(
        password_auth_enabled=settings.password_auth_enabled,
        oauth_providers=providers,
    )


@router.post("/register", response_model=TokenResponse)
async def register(
    body: RegisterRequest,
    session: Session = Depends(get_session),
) -> JSONResponse:
    auth_service = AuthService(session)
    try:
        user = auth_service.register(body.email, body.password, body.name)
    except EmailAlreadyRegisteredError as exc:
        raise HTTPException(409, detail="Email already registered") from exc
    session.commit()

    access_token = create_access_token(user.id)
    return _token_response(access_token)


@router.post("/login", response_model=TokenResponse)
async def login_password(
    body: LoginRequest,
    session: Session = Depends(get_session),
) -> JSONResponse:
    auth_service = AuthService(session)
    try:
        user = auth_service.authenticate_password(body.email, body.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(401, detail="Invalid email or password") from exc

    access_token = create_access_token(user.id)
    return _token_response(access_token)


@router.post("/token", response_model=TokenResponse)
async def exchange_token(
    body: TokenExchangeRequest,
    session: Session = Depends(get_session),
) -> JSONResponse:
    auth_service = AuthService(session)
    try:
        user = auth_service.exchange_auth_code(body.code)
    except InvalidAuthCodeError as exc:
        raise HTTPException(
            400, detail="Invalid or expired authorization code"
        ) from exc
    session.commit()

    access_token = create_access_token(user.id)
    return _token_response(access_token)


@router.get("/me", response_model=UserResponse)
async def get_me(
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


@router.post("/logout", status_code=204)
async def logout() -> Response:
    response = Response(status_code=204)
    clear_auth_cookie(response)
    return response
