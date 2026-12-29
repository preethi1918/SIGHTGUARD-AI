"""WebSocket streaming endpoint for real-time webcam frames and live telemetry."""

import asyncio
from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict, Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.vision.camera import camera_manager
from app.vision.pipeline import decode_base64_frame, decode_image_bytes

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Streaming"])


class StreamConnectionManager:
    """Tracks active WebSocket clients for frame telemetry broadcasting."""

    def __init__(self) -> None:
        self._connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> int:
        async with self._lock:
            self._connections.discard(websocket)
            return len(self._connections)

    async def broadcast_json(self, payload: Dict[str, Any]) -> None:
        async with self._lock:
            clients = list(self._connections)
        stale: list[WebSocket] = []
        for client in clients:
            try:
                await client.send_json(payload)
            except Exception:
                stale.append(client)
        if stale:
            async with self._lock:
                for client in stale:
                    self._connections.discard(client)


ws_manager = StreamConnectionManager()


@router.websocket("/ws/stream")
async def websocket_stream(websocket: WebSocket) -> None:
    """Bidirectional WebSocket handling browser webcam uploads and live telemetry."""
    await ws_manager.connect(websocket)
    loop = asyncio.get_running_loop()
    camera_manager.set_broadcaster(loop, ws_manager.broadcast_json)

    try:
        await websocket.send_json(
            {
                "type": "status",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                **camera_manager.get_status(),
            }
        )

        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break

            if message.get("bytes") is not None:
                raw_bytes = message["bytes"]
                frame = decode_image_bytes(raw_bytes)
                if frame is None:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "detail": "Received unreadable binary frame bytes.",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        }
                    )
                    continue

                telemetry = camera_manager.ingest_frame(frame, include_frame_jpeg=False)
                await ws_manager.broadcast_json(telemetry)
                continue

            text_data = message.get("text")
            if text_data is None:
                continue

            try:
                data = json.loads(text_data)
            except json.JSONDecodeError:
                await websocket.send_json(
                    {
                        "type": "error",
                        "detail": "Invalid JSON WebSocket payload.",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                )
                continue

            msg_type = data.get("type")
            if msg_type == "ping":
                await websocket.send_json(
                    {
                        "type": "pong",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        **camera_manager.get_status(),
                    }
                )
            elif msg_type == "status":
                await websocket.send_json(
                    {
                        "type": "status",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        **camera_manager.get_status(),
                    }
                )
            elif msg_type == "start":
                source = str(data.get("source") or "browser_webcam")
                device_index = int(data.get("device_index") or 0)
                device_label = data.get("device_label")
                try:
                    state = camera_manager.start(
                        source=source,  # type: ignore[arg-type]
                        device_index=device_index,
                        device_label=device_label,
                    )
                    await ws_manager.broadcast_json(
                        {
                            "type": "status",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            **state,
                        }
                    )
                except RuntimeError as exc:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "detail": str(exc),
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        }
                    )
            elif msg_type == "stop":
                state = camera_manager.stop()
                await ws_manager.broadcast_json(
                    {
                        "type": "status",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        **state,
                    }
                )
            elif msg_type == "frame":
                frame = decode_base64_frame(str(data.get("frame_jpeg") or ""))
                if frame is None:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "detail": "Invalid base64 frame image.",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        }
                    )
                    continue
                include_jpeg = bool(data.get("return_frame", False))
                telemetry = camera_manager.ingest_frame(frame, include_frame_jpeg=include_jpeg)
                await ws_manager.broadcast_json(telemetry)
            else:
                await websocket.send_json(
                    {
                        "type": "error",
                        "detail": f"Unsupported WebSocket message type: {msg_type}",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                )

    except WebSocketDisconnect:
        logger.debug("WebSocket stream client disconnected.")
    except Exception as exc:
        logger.warning("WebSocket stream terminated with error: %s", exc)
    finally:
        remaining = await ws_manager.disconnect(websocket)
        if remaining == 0:
            status_snapshot = camera_manager.get_status()
            if status_snapshot.get("running") and status_snapshot.get("source") == "browser_webcam":
                camera_manager.stop()
            camera_manager.set_broadcaster(None, None)
