"""WebSocket-to-VNC/SPICE proxy allowing browser consoles over SSH tunnels."""

import asyncio
import logging

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect

from ..audit import record_audit
from ..auth import ROLE_LEVELS, decode_token
from ..database import get_session_factory
from ..drivers.factory import get_driver

logger = logging.getLogger("kvm_orbit.console")

router = APIRouter(tags=["Consoles Graphiques (noVNC & SPICE)"])


async def _proxy_graphics_websocket(websocket: WebSocket, vm_name: str, token: str, protocol_name: str) -> None:
    try:
        payload = decode_token(token)
    except HTTPException:
        await websocket.close(code=1008)
        return

    username = payload.get("sub", "unknown")
    role = payload.get("role", "viewer")
    action_name = f"VM_CONSOLE_{protocol_name.upper()}"
    if ROLE_LEVELS.get(role, 0) < ROLE_LEVELS["operator"]:
        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            record_audit(
                db=db,
                username=username,
                role=role,
                action=action_name,
                target_type="vm",
                target_id=vm_name,
                status="denied",
                details=f"Rôle operator requis pour la console {protocol_name.upper()}",
                client_ip=websocket.client.host if websocket.client else "",
            )
        finally:
            db.close()
        await websocket.close(code=1008)
        return

    driver = get_driver()
    try:
        channel = await asyncio.to_thread(driver.open_graphics_socket, vm_name, protocol_name)
    except Exception as exc:
        logger.warning("Échec ouverture %s pour %s: %s", protocol_name.upper(), vm_name, exc)
        await websocket.close(code=1011, reason=str(exc)[:120])
        return

    requested_protocols = [
        p.strip() for p in websocket.headers.get("sec-websocket-protocol", "").split(",") if p.strip()
    ]
    subprotocol = "binary" if "binary" in requested_protocols else None
    await websocket.accept(subprotocol=subprotocol)

    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        record_audit(
            db=db,
            username=username,
            role=role,
            action=action_name,
            target_type="vm",
            target_id=vm_name,
            status="success",
            details=f"Session console {protocol_name.upper()} ouverte",
            client_ip=websocket.client.host if websocket.client else "",
        )
    finally:
        db.close()

    channel.settimeout(None)

    async def ws_to_backend() -> None:
        try:
            while True:
                data = await websocket.receive_bytes()
                if data:
                    await asyncio.to_thread(channel.sendall, data)
        except WebSocketDisconnect:
            pass

    async def backend_to_ws() -> None:
        while True:
            chunk = await asyncio.to_thread(channel.recv, 65536)
            if not chunk:
                break
            await websocket.send_bytes(chunk)

    tasks = [asyncio.create_task(ws_to_backend()), asyncio.create_task(backend_to_ws())]
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for p in pending:
            p.cancel()
        for d in done:
            exc = d.exception()
            if exc and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                logger.debug("Fin flux %s %s: %s", protocol_name.upper(), vm_name, exc)
    finally:
        try:
            channel.close()
        except Exception:
            pass
        try:
            await websocket.close()
        except Exception:
            pass


@router.websocket("/ws/vnc/{vm_name}")
async def vnc_websocket_proxy(websocket: WebSocket, vm_name: str, token: str = Query(default="")):
    await _proxy_graphics_websocket(websocket, vm_name, token, "vnc")


@router.websocket("/ws/spice/{vm_name}")
async def spice_websocket_proxy(websocket: WebSocket, vm_name: str, token: str = Query(default="")):
    await _proxy_graphics_websocket(websocket, vm_name, token, "spice")
