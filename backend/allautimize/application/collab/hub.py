"""Rooms of group automations: who is in the editor, cursors, selections, and the Yjs draft.

One room per automation on every API instance that has a connection to it. Instances talk
through Redis pub/sub (``collab:room:<id>``); who is in a room is kept in Redis
(``collab:peers:<id>``) so a new person sees everybody, whatever instance they are on.

The Yjs document of a room lives in memory of the instance and in Redis
(``collab:ydoc:<id>``, the source for other instances and after a restart); the draft
(``automations.draft_graph``) is written from it at least every 2 seconds and when the last
person leaves.

Rights: the role is checked when joining, before every change of the schema, at least every
:attr:`CollabHub.RECHECK` seconds for the rest, and at once on a signal (``collab:control``)
when a member is excluded, his role changes or the group is deleted.
"""

import asyncio
import base64
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import pycrdt as Y
from fastapi import WebSocket
from redis.asyncio import Redis  # type: ignore[import-untyped]

from allautimize.application.collab.ydoc import doc_to_graph, graph_to_doc
from allautimize.application.models.db.users import User
from allautimize.core.logger import get_logger

__all__ = ["CollabHub", "Peer", "RoleCheck", "CONTROL_CHANNEL", "COLORS"]

logger = get_logger(__name__)

#: str: Signals «re-check the roles» from the API handles of groups.
CONTROL_CHANNEL = "collab:control"
#: list[str]: Colors of people: cursors, selection frames, avatars.
COLORS = ["#e8590c", "#1c7ed6", "#2f9e44", "#ae3ec9", "#f08c00", "#0c8599", "#e03131", "#5f3dc4"]

#: Checks the role: ``(user, automation_id, session) → "owner" | "editor" | "viewer" | None``
#: (None — no access any more, or the session ended).
#: Saves the draft: ``(automation_id, graph, user_id) → None``.
RoleCheck = Callable[[User, UUID, str], Awaitable[str | None]]
SaveDraft = Callable[[UUID, dict[str, Any], UUID | None], Awaitable[None]]
LoadDraft = Callable[[UUID], Awaitable[dict[str, Any]]]


@dataclass
class Peer:
    """A person in a room (one browser tab)."""

    sid: str
    ws: WebSocket
    user: User
    role: str
    color: str
    session: str = ""
    cursor: dict[str, float] | None = None
    selection: list[str] = field(default_factory=list)
    editing: str | None = None
    checked_at: float = field(default_factory=time.monotonic)

    def public(self) -> dict[str, Any]:
        """What others see about the person."""
        return {
            "sid": self.sid,
            "user_id": str(self.user.id),
            "name": self.user.name,
            "color": self.color,
            "role": self.role,
            "cursor": self.cursor,
            "selection": self.selection,
            "editing": self.editing,
        }


@dataclass
class Room:
    """A room on this instance."""

    automation_id: UUID
    peers: dict[str, Peer] = field(default_factory=dict)
    doc: Y.Doc | None = None
    dirty: bool = False
    last_editor: UUID | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


class CollabHub:
    """All rooms of the instance. One per API process (created in the lifespan)."""

    #: float: The role of a person is checked again at least this often, seconds.
    RECHECK = 5.0
    #: float: The draft is written at least this often, seconds.
    FLUSH = 2.0
    #: int: A record about a person in Redis lives this long without a heartbeat, seconds.
    PEER_TTL = 60
    #: int: Most people in one room.
    MAX_PEERS = 30
    #: int: Largest message of a browser, characters (a Yjs update of a big schema fits).
    MAX_MESSAGE = 1_000_000

    def __init__(
        self, redis: Redis, check_role: RoleCheck, load_draft: LoadDraft, save_draft: SaveDraft
    ) -> None:
        """Init hub.

        Args:
            redis: Redis (pub/sub between instances, people of rooms, Yjs documents).
            check_role: Role of a user on an automation now (from the database).
            load_draft: The draft graph of an automation.
            save_draft: Write the draft graph.
        """
        self._redis = redis
        self._check_role = check_role
        self._load_draft = load_draft
        self._save_draft = save_draft
        self._instance = uuid.uuid4().hex
        self._rooms: dict[UUID, Room] = {}
        self._pubsub = redis.pubsub()
        self._tasks: list[asyncio.Task[None]] = []

    # ── lifecycle ──

    async def start(self) -> None:
        """Listen to other instances and write drafts in the background."""
        await self._pubsub.subscribe(CONTROL_CHANNEL)
        self._tasks = [
            asyncio.create_task(self._listen(), name="collab-listen"),
            asyncio.create_task(self._flush_loop(), name="collab-flush"),
        ]

    async def stop(self) -> None:
        """Write what is not written and close the connections."""
        for task in self._tasks:
            task.cancel()
        for room in list(self._rooms.values()):
            await self._flush(room)
            for peer in list(room.peers.values()):
                await self._close(peer, 1001, "server_restart")
        await self._pubsub.aclose()

    # ── connections ──

    async def serve(
        self, ws: WebSocket, user: User, automation_id: UUID, role: str, session: str
    ) -> None:
        """Serve one connection until it closes (the role is already checked)."""
        room = self._rooms.get(automation_id)
        if room is None:
            room = Room(automation_id)
            self._rooms[automation_id] = room
            await self._pubsub.subscribe(self._channel(automation_id))
        if len(room.peers) >= self.MAX_PEERS:
            await ws.close(code=4429, reason="too_many_people")
            return
        color = COLORS[len(room.peers) % len(COLORS)]
        peer = Peer(uuid.uuid4().hex[:12], ws, user, role, color, session)
        room.peers[peer.sid] = peer
        try:
            await self._send(
                peer, {"t": "hello", "me": peer.public(), "peers": await self._peers(room)}
            )
            await self._remember(room, peer)
            await self._broadcast(room, {"t": "peer", "peer": peer.public()}, exclude=peer.sid)
            while True:
                message = await ws.receive_text()
                if len(message) > self.MAX_MESSAGE:
                    await self._close(peer, 4413, "too_large")
                    break
                if not await self._handle(room, peer, json.loads(message)):
                    break
        except Exception as error:  # boundary: a closed or broken socket ends only this peer
            if type(error).__name__ not in {"WebSocketDisconnect", "ConnectionClosed"}:
                logger.info("Collab connection closed.", extra={"context": {"error": repr(error)}})
        finally:
            await self._leave(room, peer)

    async def _handle(self, room: Room, peer: Peer, msg: dict[str, Any]) -> bool:
        """One message of a person. Returns ``False`` to close the connection."""
        kind = msg.get("t")
        if time.monotonic() - peer.checked_at > self.RECHECK and not await self._recheck(
            room, peer
        ):
            return False
        if kind == "ping":
            await self._send(peer, {"t": "pong"})
        elif kind == "aware":
            cursor = msg.get("cursor")
            peer.cursor = (
                {"x": float(cursor["x"]), "y": float(cursor["y"])}
                if isinstance(cursor, dict) and "x" in cursor and "y" in cursor
                else None
            )
            peer.selection = [str(s) for s in (msg.get("selection") or [])][:50]
            editing = msg.get("editing")
            peer.editing = str(editing) if editing and peer.role != "viewer" else None
            await self._broadcast(room, {"t": "peer", "peer": peer.public()}, exclude=peer.sid)
            await self._remember(room, peer)
        elif kind == "sync":
            await self._sync(room, peer, msg)
        elif kind == "update":
            # Перед правкой — свежая проверка роли: наблюдателя или исключённого не пустим.
            if not await self._recheck(room, peer):
                return False
            if peer.role == "viewer":
                await self._send(peer, {"t": "error", "reason": "readonly"})
                return True
            await self._apply(room, peer, base64.b64decode(str(msg.get("u", ""))))
        return True

    async def _leave(self, room: Room, peer: Peer) -> None:
        room.peers.pop(peer.sid, None)
        await self._redis.hdel(self._peers_key(room.automation_id), peer.sid)
        await self._broadcast(room, {"t": "leave", "sid": peer.sid})
        if not room.peers:
            await self._flush(room)
            self._rooms.pop(room.automation_id, None)
            await self._pubsub.unsubscribe(self._channel(room.automation_id))
            if not await self._redis.hlen(self._peers_key(room.automation_id)):
                await self._redis.delete(self._doc_key(room.automation_id))

    # ── rights ──

    async def _recheck(self, room: Room, peer: Peer) -> bool:
        """Role from the database; no access — the connection is closed. ``False`` — closed."""
        peer.checked_at = time.monotonic()
        try:
            role = await self._check_role(peer.user, room.automation_id, peer.session)
        except Exception:  # boundary: the database is down — keep the role, try later
            logger.warning("Collab role check failed.", exc_info=True)
            return True
        if role is None:
            await self._close(peer, 4403, "no_access")
            return False
        if role != peer.role:
            peer.role = role
            await self._send(peer, {"t": "role", "role": role})
            await self._broadcast(room, {"t": "peer", "peer": peer.public()}, exclude=peer.sid)
        return True

    async def _on_control(self, data: dict[str, Any]) -> None:
        """A member was excluded, his role changed, or the automation/group was deleted."""
        user_id = data.get("user_id")
        automation_id = data.get("automation_id")
        for room in list(self._rooms.values()):
            if automation_id and str(room.automation_id) != automation_id:
                continue
            for peer in list(room.peers.values()):
                if user_id and str(peer.user.id) != user_id:
                    continue
                if automation_id and data.get("deleted"):
                    await self._close(peer, 4404, "deleted")
                    continue
                await self._recheck(room, peer)

    # ── Yjs ──

    async def _document(self, room: Room) -> Y.Doc:
        """The document of the room: from memory, from Redis, or built from the draft."""
        async with room.lock:
            if room.doc is not None:
                return room.doc
            key = self._doc_key(room.automation_id)
            stored = await self._redis.get(key)
            if stored is None:
                built = graph_to_doc(await self._load_draft(room.automation_id))
                # Первым может оказаться другой экземпляр: берём то, что легло в Redis.
                await self._redis.set(key, built.get_update(), nx=True, ex=86400)
                stored = await self._redis.get(key)
            doc: Y.Doc = Y.Doc()
            doc.apply_update(stored)
            room.doc = doc
            return doc

    async def _sync(self, room: Room, peer: Peer, msg: dict[str, Any]) -> None:
        """Exchange of missing changes: the browser sends its state vector, gets the rest."""
        doc = await self._document(room)
        state = base64.b64decode(str(msg.get("sv", ""))) if msg.get("sv") else None
        diff = doc.get_update(state) if state else doc.get_update()
        await self._send(peer, {"t": "sync", "u": _b64(diff), "sv": _b64(doc.get_state())})

    async def _apply(self, room: Room, peer: Peer, update: bytes) -> None:
        doc = await self._document(room)
        doc.apply_update(update)
        room.dirty = True
        room.last_editor = peer.user.id
        message = {"t": "update", "u": _b64(update), "by": peer.sid}
        await self._broadcast(room, message, exclude=peer.sid)

    async def flush_now(self, automation_id: UUID) -> None:
        """Write the draft of the room now (before publishing: «состояние на момент нажатия»)."""
        room = self._rooms.get(automation_id)
        if room is not None:
            await self._flush(room)

    async def notify(self, automation_id: UUID, message: dict[str, Any]) -> None:
        """Tell everybody in the room (on every instance), e.g. «опубликована версия 7»."""
        room = self._rooms.get(automation_id) or Room(automation_id)
        await self._broadcast(room, message)

    async def _flush(self, room: Room) -> None:
        if not room.dirty or room.doc is None:
            return
        room.dirty = False
        try:
            await self._save_draft(room.automation_id, doc_to_graph(room.doc), room.last_editor)
            await self._redis.set(
                self._doc_key(room.automation_id), room.doc.get_update(), ex=86400
            )
        except Exception:  # boundary: try again on the next tick
            room.dirty = True
            logger.warning(
                "Collab draft is not saved.",
                extra={"context": {"automation_id": str(room.automation_id)}},
                exc_info=True,
            )

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(self.FLUSH)
            for room in list(self._rooms.values()):
                await self._flush(room)
            for room in list(self._rooms.values()):
                for peer in list(room.peers.values()):
                    await self._remember(room, peer)

    # ── between instances ──

    async def _broadcast(
        self, room: Room, message: dict[str, Any], exclude: str | None = None
    ) -> None:
        """To local people now, to other instances through Redis."""
        await self._local(room, message, exclude)
        envelope = {"from": self._instance, "exclude": exclude, "msg": message}
        await self._redis.publish(self._channel(room.automation_id), json.dumps(envelope))

    async def _local(self, room: Room, message: dict[str, Any], exclude: str | None) -> None:
        for peer in list(room.peers.values()):
            if peer.sid != exclude:
                await self._send(peer, message)

    async def _listen(self) -> None:
        while True:
            try:
                item = await self._pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            except Exception:  # boundary: Redis blinked — keep listening
                logger.warning("Collab pub/sub read failed.", exc_info=True)
                await asyncio.sleep(1)
                continue
            if item is None:
                continue
            channel = (
                item["channel"].decode() if isinstance(item["channel"], bytes) else item["channel"]
            )
            data = json.loads(item["data"])
            if channel == CONTROL_CHANNEL:
                await self._on_control(data)
                continue
            if data.get("from") == self._instance:
                continue
            room = self._rooms.get(UUID(channel.rsplit(":", 1)[1]))
            if room is None:
                continue
            msg = data["msg"]
            if msg.get("t") == "update" and room.doc is not None:
                room.doc.apply_update(base64.b64decode(msg["u"]))
            await self._local(room, msg, data.get("exclude"))

    async def _peers(self, room: Room) -> list[dict[str, Any]]:
        """Everybody in the room on all instances (records fresher than :attr:`PEER_TTL`)."""
        raw = await self._redis.hgetall(self._peers_key(room.automation_id))
        now = time.time()
        result = []
        for value in raw.values():
            item = json.loads(value)
            if now - item.pop("ts", 0) < self.PEER_TTL:
                result.append(item)
        return result

    async def _remember(self, room: Room, peer: Peer) -> None:
        key = self._peers_key(room.automation_id)
        await self._redis.hset(key, peer.sid, json.dumps({**peer.public(), "ts": time.time()}))
        await self._redis.expire(key, self.PEER_TTL)

    # ── helpers ──

    @staticmethod
    async def _send(peer: Peer, message: dict[str, Any]) -> None:
        try:
            await peer.ws.send_text(json.dumps(message, ensure_ascii=False))
        except Exception:  # boundary: the socket is closing — its loop ends it
            pass

    async def _close(self, peer: Peer, code: int, reason: str) -> None:
        await self._send(peer, {"t": "kick", "reason": reason})
        try:
            await peer.ws.close(code=code, reason=reason)
        except Exception:  # boundary: already closed
            pass

    @staticmethod
    def _channel(automation_id: UUID) -> str:
        return f"collab:room:{automation_id}"

    @staticmethod
    def _peers_key(automation_id: UUID) -> str:
        return f"collab:peers:{automation_id}"

    @staticmethod
    def _doc_key(automation_id: UUID) -> str:
        return f"collab:ydoc:{automation_id}"
