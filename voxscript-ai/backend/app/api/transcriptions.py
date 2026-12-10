"""
Transcription CRUD API router.

POST   /api/transcriptions            → create a completed transcription
GET    /api/transcriptions            → paginated list (search, sort, date filter)
GET    /api/transcriptions/stats      → dashboard aggregate stats
GET    /api/transcriptions/{id}       → fetch one
PUT    /api/transcriptions/{id}       → rename / edit content
DELETE /api/transcriptions/{id}       → remove

All routes require a valid Bearer JWT.  Users can only see and
modify their own transcriptions.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.core.dependencies import CurrentUser, get_transcription_service
from app.schemas.transcription import (
    CreateTranscriptionRequest,
    DashboardStatsResponse,
    PaginatedTranscriptionsResponse,
    TranscriptionQueryParams,
    TranscriptionResponse,
    UpdateTranscriptionRequest,
)
from app.services.transcription_service import (
    TranscriptionNotFoundError,
    TranscriptionOwnershipError,
    TranscriptionService,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/transcriptions", tags=["Transcriptions"])


def _map_service_error(exc: Exception) -> HTTPException:
    if isinstance(exc, TranscriptionOwnershipError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, TranscriptionNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="An unexpected error occurred.",
    )


@router.post(
    "",
    response_model=TranscriptionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save a completed transcription",
)
async def create_transcription(
    body: CreateTranscriptionRequest,
    current_user: CurrentUser,
    svc: TranscriptionService = Depends(get_transcription_service),
) -> TranscriptionResponse:
    """
    Persist a finished transcription (typically called by the client
    after a live WebSocket session ends, or to import text).
    """
    try:
        t = await svc.create_from_request(current_user.id, body)
        return svc.to_response(t)
    except (TranscriptionNotFoundError, TranscriptionOwnershipError) as exc:
        raise _map_service_error(exc) from exc


@router.get(
    "",
    response_model=PaginatedTranscriptionsResponse,
    summary="List the current user's transcriptions",
)
async def list_transcriptions(
    current_user: CurrentUser,
    params: TranscriptionQueryParams = Depends(),
    svc: TranscriptionService = Depends(get_transcription_service),
) -> PaginatedTranscriptionsResponse:
    """
    Paginated listing with optional substring search, newest/oldest
    sorting, and created_at date-range filtering.
    """
    # Validate range parameters
    if params.min_duration is not None and params.max_duration is not None:
        if params.min_duration > params.max_duration:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="min_duration must be less than or equal to max_duration"
            )
    
    if params.min_words is not None and params.max_words is not None:
        if params.min_words > params.max_words:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="min_words must be less than or equal to max_words"
            )
    
    try:
        return await svc.list_for_user(current_user.id, params)
    except (TranscriptionNotFoundError, TranscriptionOwnershipError) as exc:
        raise _map_service_error(exc) from exc


@router.get(
    "/stats",
    response_model=DashboardStatsResponse,
    summary="Dashboard aggregate statistics",
)
async def get_dashboard_stats(
    current_user: CurrentUser,
    svc: TranscriptionService = Depends(get_transcription_service),
) -> DashboardStatsResponse:
    """
    Totals (count, duration, words), language breakdown, and the
    five most recent transcriptions for the current user.
    """
    try:
        stats = await svc.get_stats(current_user.id)
        return DashboardStatsResponse(**stats)
    except (TranscriptionNotFoundError, TranscriptionOwnershipError) as exc:
        raise _map_service_error(exc) from exc


@router.get(
    "/{transcription_id}",
    response_model=TranscriptionResponse,
    summary="Fetch one transcription by id",
)
async def get_transcription(
    transcription_id: str,
    current_user: CurrentUser,
    svc: TranscriptionService = Depends(get_transcription_service),
) -> TranscriptionResponse:
    try:
        t = await svc.get_for_user(current_user.id, transcription_id)
        return svc.to_response(t)
    except (TranscriptionNotFoundError, TranscriptionOwnershipError) as exc:
        raise _map_service_error(exc) from exc


@router.put(
    "/{transcription_id}",
    response_model=TranscriptionResponse,
    summary="Rename or edit a transcription",
)
async def update_transcription(
    transcription_id: str,
    body: UpdateTranscriptionRequest,
    current_user: CurrentUser,
    svc: TranscriptionService = Depends(get_transcription_service),
) -> TranscriptionResponse:
    try:
        t = await svc.update_for_user(current_user.id, transcription_id, body)
        return svc.to_response(t)
    except (TranscriptionNotFoundError, TranscriptionOwnershipError) as exc:
        raise _map_service_error(exc) from exc


@router.delete(
    "/{transcription_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a transcription",
)
async def delete_transcription(
    transcription_id: str,
    current_user: CurrentUser,
    svc: TranscriptionService = Depends(get_transcription_service),
) -> Response:
    try:
        await svc.delete_for_user(current_user.id, transcription_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except (TranscriptionNotFoundError, TranscriptionOwnershipError) as exc:
        raise _map_service_error(exc) from exc
