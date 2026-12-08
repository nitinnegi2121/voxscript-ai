"""
Authentication API router.

POST /api/auth/register  → register a new user
POST /api/auth/login     → login, receive JWT
GET  /api/auth/me        → current user profile (protected)
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import CurrentUser, get_auth_service
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.auth_service import AuthService, AuthenticationError, DuplicateEmailError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
async def register(
    body: RegisterRequest,
    auth_svc: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """
    Create a new account and return an access token.

    - **name**: 2–100 characters
    - **email**: valid email address (must be unique)
    - **password**: 8–128 characters, requires uppercase and digit
    """
    try:
        return await auth_svc.register(body)
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Login and receive a JWT access token",
)
async def login(
    body: LoginRequest,
    auth_svc: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """
    Authenticate with email and password.

    Returns a Bearer token valid for the configured expiry window.
    The same error message is returned for wrong email and wrong
    password to prevent user enumeration.
    """
    try:
        return await auth_svc.login(body)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get the current authenticated user's profile",
)
async def get_me(current_user: CurrentUser) -> UserResponse:
    """
    Returns the profile of the user identified by the Bearer token.

    Requires a valid JWT in the `Authorization: Bearer <token>` header.
    """
    return UserResponse(
        id=current_user.id,
        name=current_user.name,
        email=current_user.email,
        created_at=current_user.created_at,
        updated_at=current_user.updated_at,
    )
