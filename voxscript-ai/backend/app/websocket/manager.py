"""
WebSocket connection manager.

Tracks all active WebSocket connections by user_id.
Provides clean connect / disconnect / broadcast helpers.

Each connection is identified by a unique session_id (UUID4).
A single user can hold multiple simultaneous connections
(e.g. two browser tabs), each with its own session.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import WebSocket

logger = logging.getLogger(__name__)


@dataclass
class WebSocketSession:
    session_id: str
    user_id: str
    websocket: WebSocket
    connected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    is_recording: bool = False


class ConnectionManager:
    """
    Thread-safe (single-event-loop) registry of active WebSocket sessions.

    Usage:
        manager = ConnectionManager()          # singleton in app state
        session = await manager.connect(ws, user_id)
        await manager.send_json(session.session_id, {"type": "ready"})
        await manager.disconnect(session.session_id)
    """

    def __init__(self) -> None:
        # session_id → WebSocketSession
        self._sessions: Dict[str, WebSocketSession] = {}

    # ── Connect / disconnect ──────────────────────────────────────────────────

    async def connect(self, websocket: WebSocket, user_id: str) -> WebSocketSession:
        """Accept a new WebSocket connection and register it."""
        await websocket.accept()
        session = WebSocketSession(
            session_id=str(uuid.uuid4()),
            user_id=user_id,
            websocket=websocket,
        )
        self._sessions[session.session_id] = session
        logger.info(
            "WS connect  user=%s session=%s  total=%d",
            user_id, session.session_id, len(self._sessions),
        )
        return session

    async def disconnect(self, session_id: str) -> None:
        """Remove the session and close the WebSocket if still open."""
        session = self._sessions.pop(session_id, None)
        if session is None:
            return
        try:
            await session.websocket.close()
        except Exception:
            pass  # already closed by client
        logger.info(
            "WS disconnect session=%s  total=%d",
            session_id, len(self._sessions),
        )

    # ── Send helpers ──────────────────────────────────────────────────────────

    async def send_json(self, session_id: str, data: dict) -> bool:
        """
        Send a JSON message to a specific session.
        Returns False if the session no longer exists or the send fails.
        """
        session = self._sessions.get(session_id)
        if session is None:
            return False
        try:
            await session.websocket.send_json(data)
            return True
        except Exception as exc:
            logger.warning("WS send_json failed session=%s: %s", session_id, exc)
            return False

    async def send_bytes(self, session_id: str, data: bytes) -> bool:
        """Send raw bytes to a specific session."""
        session = self._sessions.get(session_id)
        if session is None:
            return False
        try:
            await session.websocket.send_bytes(data)
            return True
        except Exception as exc:
            logger.warning("WS send_bytes failed session=%s: %s", session_id, exc)
            return False

    # ── Introspection ─────────────────────────────────────────────────────────

    def get_session(self, session_id: str) -> Optional[WebSocketSession]:
        return self._sessions.get(session_id)

    def get_user_sessions(self, user_id: str) -> List[WebSocketSession]:
        return [s for s in self._sessions.values() if s.user_id == user_id]

    @property
    def active_count(self) -> int:
        return len(self._sessions)


# Module-level singleton — imported by main.py and injected into the handler.
manager = ConnectionManager()
