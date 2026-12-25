"""Joint editing of group automations: presence, rights in the WebSocket, Yjs draft.

Standard ``unittest``; Redis and sockets are in-memory fakes. Run from ``backend``:
``uv run python -m unittest discover -s tests``.
"""

import asyncio
import base64
import json
import sys
import types
import unittest
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

try:  # without .env the real settings do not load
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

import pycrdt as Y  # noqa: E402

from allautimize.application.collab.hub import CollabHub  # noqa: E402
from allautimize.application.collab.ydoc import doc_to_graph, graph_to_doc  # noqa: E402
from allautimize.application.models.db.users import User  # noqa: E402

NOW = datetime.now(UTC)
GRAPH = {
    "schema_version": 1,
    "nodes": [
        {"id": "n1", "type": "telegram.send_message", "version": 1, "ui": {"x": 1, "y": 2},
         "settings": {"text": "привет", "limit": 3}},
    ],
    "edges": [],
}  # fmt: skip


class FakePubSub:
    async def subscribe(self, *channels: str) -> None: ...

    async def unsubscribe(self, *channels: str) -> None: ...

    async def get_message(self, **_: Any) -> None:
        await asyncio.sleep(0.01)

    async def aclose(self) -> None: ...


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.published: list[tuple[str, dict[str, Any]]] = []

    def pubsub(self) -> FakePubSub:
        return FakePubSub()

    async def publish(self, channel: str, message: str) -> None:
        self.published.append((channel, json.loads(message)))

    async def hset(self, key: str, field: str, value: str) -> None:
        self.data.setdefault(key, {})[field] = value

    async def hdel(self, key: str, field: str) -> None:
        self.data.get(key, {}).pop(field, None)

    async def hlen(self, key: str) -> int:
        return len(self.data.get(key, {}))

    async def hgetall(self, key: str) -> dict[str, str]:
        return dict(self.data.get(key, {}))

    async def expire(self, key: str, ttl: int) -> None: ...

    async def get(self, key: str) -> Any:
        return self.data.get(key)

    async def set(self, key: str, value: Any, nx: bool = False, ex: int | None = None) -> None:
        if not (nx and key in self.data):
            self.data[key] = value

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)


class FakeSocket:
    def __init__(self) -> None:
        self.inbox: asyncio.Queue[str] = asyncio.Queue()
        self.sent: list[dict[str, Any]] = []
        self.closed: tuple[int, str] | None = None

    async def receive_text(self) -> str:
        text = await self.inbox.get()
        if text == "__close__":
            raise ConnectionError("closed")
        return text

    async def send_text(self, text: str) -> None:
        self.sent.append(json.loads(text))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = (code, reason)
        await self.inbox.put("__close__")

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in self.sent if m.get("t") == kind]


def user(name: str) -> User:
    return User.model_validate(
        {"id": uuid4(), "telegram_id": 1, "username": None, "name": name, "role": "user",
         "status": "active", "created_at": NOW, "last_login_at": NOW, "decided_at": None,
         "decided_by": None}
    )  # fmt: skip


async def settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


class CollabHubTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.roles: dict[UUID, str | None] = {}
        self.saved: list[dict[str, Any]] = []

        async def check_role(u: User, automation_id: UUID, session: str) -> str | None:
            return self.roles.get(u.id)

        async def load_draft(automation_id: UUID) -> dict[str, Any]:
            return GRAPH

        async def save_draft(automation_id: UUID, graph: dict[str, Any], user_id: Any) -> None:
            self.saved.append(graph)

        self.redis = FakeRedis()
        self.hub = CollabHub(self.redis, check_role, load_draft, save_draft)  # type: ignore[arg-type]
        self.automation = uuid4()
        self.tasks: list[asyncio.Task[None]] = []

    async def join(self, name: str, role: str) -> tuple[FakeSocket, User]:
        u = user(name)
        self.roles[u.id] = role
        ws = FakeSocket()
        self.tasks.append(
            asyncio.create_task(self.hub.serve(ws, u, self.automation, role, "s"))  # type: ignore[arg-type]
        )
        await settle()
        return ws, u

    async def send(self, ws: FakeSocket, message: dict[str, Any]) -> None:
        await ws.inbox.put(json.dumps(message))
        await settle()

    async def asyncTearDown(self) -> None:
        for task in self.tasks:
            task.cancel()

    async def test_presence_and_cursors(self) -> None:
        anna, _ = await self.join("Анна", "editor")
        boris, _ = await self.join("Борис", "viewer")
        hello = boris.of("hello")[0]
        self.assertEqual([p["name"] for p in hello["peers"]], ["Анна"])  # себя клиент знает из me
        self.assertEqual(anna.of("peer")[-1]["peer"]["name"], "Борис")
        # Наблюдатель показывает курсор, но «правит» не может.
        await self.send(boris, {"t": "aware", "cursor": {"x": 10, "y": 20}, "editing": "n1"})
        peer = anna.of("peer")[-1]["peer"]
        self.assertEqual((peer["cursor"], peer["editing"]), ({"x": 10.0, "y": 20.0}, None))

    async def test_viewer_cannot_change_the_schema(self) -> None:
        anna, _ = await self.join("Анна", "editor")
        boris, _ = await self.join("Борис", "viewer")
        await self.send(boris, {"t": "sync"})
        doc = Y.Doc()
        doc.apply_update(base64.b64decode(boris.of("sync")[0]["u"]))
        doc.get("nodes", type=Y.Map).pop("n1")
        await self.send(boris, {"t": "update", "u": base64.b64encode(doc.get_update()).decode()})
        self.assertEqual(boris.of("error")[0]["reason"], "readonly")
        self.assertEqual(anna.of("update"), [])

    async def test_editor_change_reaches_others_and_the_draft(self) -> None:
        anna, _ = await self.join("Анна", "editor")
        boris, _ = await self.join("Борис", "editor")
        await self.send(anna, {"t": "sync"})
        doc = Y.Doc()
        doc.apply_update(base64.b64decode(anna.of("sync")[0]["u"]))
        state = doc.get_state()
        node = doc.get("nodes", type=Y.Map)["n1"]
        text = node["settings"]["text"]
        text += ", мир"
        await self.send(anna, {"t": "update", "u": base64.b64encode(doc.get_update(state)).decode()})
        self.assertEqual(len(boris.of("update")), 1)
        await self.hub.flush_now(self.automation)
        self.assertEqual(self.saved[-1]["nodes"][0]["settings"], {"text": "привет, мир", "limit": 3})

    async def test_excluded_member_is_disconnected(self) -> None:
        anna, anna_user = await self.join("Анна", "editor")
        self.roles[anna_user.id] = None
        await self.hub._on_control({"group_id": str(uuid4()), "user_id": str(anna_user.id)})
        await settle()
        self.assertEqual(anna.closed, (4403, "no_access"))

    async def test_role_down_is_told(self) -> None:
        anna, anna_user = await self.join("Анна", "editor")
        self.roles[anna_user.id] = "viewer"
        await self.hub._on_control({"user_id": str(anna_user.id)})
        self.assertEqual(anna.of("role")[-1]["role"], "viewer")


class YDocTest(unittest.TestCase):
    def test_round_trip_and_dangling_edges(self) -> None:
        graph = {**GRAPH, "edges": [{"id": "e1", "source": "n1", "source_port": "out", "target": "gone"}]}
        out = doc_to_graph(graph_to_doc(graph))
        self.assertEqual(out["nodes"][0]["settings"], {"text": "привет", "limit": 3})
        self.assertEqual(out["edges"], [])

    def test_two_people_change_different_blocks(self) -> None:
        base = graph_to_doc(GRAPH)
        a, b = Y.Doc(), Y.Doc()
        a.apply_update(base.get_update())
        b.apply_update(base.get_update())
        a.get("nodes", type=Y.Map)["n1"]["x"] = 100
        text = b.get("nodes", type=Y.Map)["n1"]["settings"]["text"]
        text += "!"
        a.apply_update(b.get_update(a.get_state()))
        node = doc_to_graph(a)["nodes"][0]
        self.assertEqual((node["ui"]["x"], node["settings"]["text"]), (100.0, "привет!"))


if __name__ == "__main__":
    unittest.main()
