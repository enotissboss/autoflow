"""«ИИ: данные с видео» (TZ-aurora, этап 12): кадры через ffprobe/ffmpeg, кадры — картинки запуска,
чтение — логикой «ИИ: данные с фото». ffmpeg подменён: на машине разработчика его может не быть.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import json
import sys
import types
import unittest
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.ai import video  # noqa: E402
from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402

BLOCK = default_registry().get("ai.read_video", 1)


class FakeProcess:
    def __init__(self, out: bytes, code: int = 0) -> None:
        self.out, self.returncode = out, code

    async def communicate(self) -> tuple[bytes, bytes]:
        return self.out, b""


def _tools(duration: bytes = b"12.0\n", code: int = 0) -> tuple[Any, list[list[str]]]:
    calls: list[list[str]] = []

    async def exec_(*args: str, **_: Any) -> FakeProcess:
        calls.append(list(args))
        if args[0] == "ffprobe":
            return FakeProcess(duration, code)
        return FakeProcess(b"\xff\xd8 jpeg " + str(len(calls)).encode(), code)

    return exec_, calls


class FramesTest(unittest.TestCase):
    def _frames(self, count: int, **tools: Any) -> tuple[list[bytes], list[list[str]]]:
        exec_, calls = _tools(**tools)
        with (
            patch.object(video.shutil, "which", return_value="/usr/bin/x"),
            patch.object(video.asyncio, "create_subprocess_exec", exec_),
        ):
            return asyncio.run(video.video_frames(b"mp4", count)), calls

    def test_evenly_spaced_frames(self) -> None:
        frames, calls = self._frames(4)
        self.assertEqual(len(frames), 4)
        moments = [c[c.index("-ss") + 1] for c in calls[1:]]
        self.assertEqual(moments, ["1.500", "4.500", "7.500", "10.500"])  # 12 s in 4 parts
        self.assertIn("mjpeg", calls[1])

    def test_errors(self) -> None:
        with self.assertRaises(FatalError):
            self._frames(2, code=1)  # not a video
        with self.assertRaises(FatalError):
            self._frames(2, duration=b"N/A")
        with patch.object(video.shutil, "which", return_value=None):
            with self.assertRaises(FatalError) as caught:
                asyncio.run(video.video_frames(b"mp4", 2))
        self.assertIn("ffmpeg", str(caught.exception).replace("ffprobe", "ffmpeg"))


class BlockTest(unittest.TestCase):
    def test_frames_are_read_as_photos(self) -> None:
        settings = BLOCK.parse_settings(
            {
                "credential_id": str(uuid.uuid4()),
                "video": "u-100:55",
                "frames": 3,
                "instruction": "Кружок кассира",
                "fields": [{"name": "Машинка открыта", "kind": "bool"}],
            }
        )
        kept: list[bytes] = []

        async def keep(data: bytes) -> str:
            kept.append(data)
            return f"shot:run:{len(kept)}"

        ai = MagicMock(ask=AsyncMock(return_value=MagicMock(text=json.dumps({"Машинка открыта": True}))))
        ctx = MagicMock(
            download_telegram_file=AsyncMock(return_value=b"mp4"),
            keep_image=keep,
            photo=AsyncMock(side_effect=lambda ref: ref.encode()),
            ai=AsyncMock(return_value=ai),
        )
        with patch(
            "allautimize.application.blocks.ai.read_video.video_frames",
            AsyncMock(return_value=[b"f1", b"f2", b"f3"]),
        ):
            result = asyncio.run(BLOCK.run(settings, ctx))
        self.assertEqual(result.port, "recognized")
        self.assertIs(result.output.values["Машинка открыта"], True)
        _, _, prompt, images = ai.ask.await_args.args
        self.assertEqual(images, [b"shot:run:1", b"shot:run:2", b"shot:run:3"])
        self.assertIn("кадры одного видео", prompt)
        self.assertIn("Кружок кассира", prompt)

    def test_settings(self) -> None:
        base = {"credential_id": str(uuid.uuid4()), "fields": [{"name": "a"}]}
        with self.assertRaises(FatalError):
            BLOCK.parse_settings(base)  # no video
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({**base, "video": "x", "frames": 9})
        schema = BLOCK.settings_schema()
        self.assertTrue(schema["properties"]["photos"].get("x-hidden"))
        self.assertNotIn("photos", schema.get("required", []))


if __name__ == "__main__":
    unittest.main()
