"""413 before the body is read; «Помощь ИИ» has its own limit for files.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import unittest

from allautimize.infrastructure.middlewares.body_size import BodySizeLimitMiddleware

_ASSISTANT = r"/api/v1/automations/[0-9a-fA-F-]+/assistant"


class BodySizeTest(unittest.TestCase):
    def _status(self, path: str, length: int) -> int:
        async def app(scope, receive, send) -> None:  # type: ignore[no-untyped-def]
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        sent: list[dict] = []

        async def send(message: dict) -> None:
            sent.append(message)

        async def receive() -> dict:
            return {"type": "http.request", "body": b""}

        middleware = BodySizeLimitMiddleware(app, max_bytes=100, overrides={_ASSISTANT: 1000})
        scope = {"type": "http", "path": path, "headers": [(b"content-length", str(length).encode())]}
        asyncio.run(middleware(scope, receive, send))  # type: ignore[arg-type]
        return int(sent[0]["status"])

    def test_limits(self) -> None:
        self.assertEqual(self._status("/api/v1/automations", 50), 200)
        self.assertEqual(self._status("/api/v1/automations", 500), 413)
        path = "/api/v1/automations/497f6eca-6276-4993-bfeb-53cbbbba6f08/assistant"
        self.assertEqual(self._status(path, 500), 200)
        self.assertEqual(self._status(path, 5000), 413)
        self.assertEqual(self._status(path + "/history", 500), 413)


if __name__ == "__main__":
    unittest.main()
