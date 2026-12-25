"""Action ``ai.read_video`` («ИИ: данные с видео», TZ-aurora, этап 12): fields from a video or a
round video (кружок) — «two documents are shown», «the counting machine is open», «a laptop and a
red flash drive are in the backpack».

The video is cut into evenly spaced frames (``ai/video.py``), the frames are kept as pictures of
the run, and «ИИ: данные с фото» reads them: the same fields, prompt, retry and outputs.
"""

from typing import Any, ClassVar

from pydantic import Field

from allautimize.application.blocks.ai.ask import PHOTO_NEEDS_BOT
from allautimize.application.blocks.ai.read_photo import (
    PhotosValue,
    ReadPhoto,
    ReadPhotoOutput,
    ReadPhotoSettings,
)
from allautimize.application.blocks.ai.video import MAX_FRAMES, MIN_FRAMES, video_frames
from allautimize.application.blocks.base import BlockResult, ExecutionContext, template_field
from allautimize.application.blocks.telegram.base import TELEGRAM_CREDENTIAL

__all__ = ["ReadVideo", "ReadVideoSettings"]

#: str: What the model is told about the pictures.
_FRAMES_NOTE = "Это кадры одного видео по порядку: значения ищи на всех кадрах вместе."


class ReadVideoSettings(ReadPhotoSettings):
    """Settings of ``ai.read_video``: a video instead of photos, how many frames."""

    # The photos are the frames: the block fills them, the form does not show them.
    photos: PhotosValue = Field(default_factory=list, json_schema_extra={"x-hidden": True})
    video: str = template_field(
        "Видео или кружок (file_id)",
        min_length=1,
        examples=["{{ n1.message.media.file_id }}"],
        description="Скачивает бот или аккаунт этой автоматизации",
    )
    frames: int = Field(
        default=4,
        ge=MIN_FRAMES,
        le=MAX_FRAMES,
        title="Сколько кадров показать ИИ",
        description="Больше кадров — точнее и дороже",
    )


class ReadVideo(ReadPhoto):
    """Reads typed fields from the frames of a video or a round video."""

    type: ClassVar[str] = "ai.read_video"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {"model", "instruction", "screen_types", "frames"}
    )
    title: ClassVar[str] = "ИИ: данные с видео"
    description: ClassVar[str] = (
        "Смотрит кадры видео или кружка и читает названные поля — да/нет, числа, текст. "
        "Выходы «Распознано» и «Не распознано»."
    )
    timeout: ClassVar[float] = 300.0
    Settings = ReadVideoSettings  # type: ignore[assignment]
    Output = ReadPhotoOutput

    def schema_requirement(self, settings: dict[str, Any]) -> tuple[str, str] | None:
        """The video of Telegram is downloaded by a bot or an account of the automation."""
        return TELEGRAM_CREDENTIAL, PHOTO_NEEDS_BOT

    async def run(  # type: ignore[override]
        self, settings: ReadVideoSettings, ctx: ExecutionContext
    ) -> BlockResult[ReadPhotoOutput]:
        """Cut the frames, keep them as pictures of the run, read them as photos.

        Raises:
            FatalError: No video, no ffmpeg, not a video, key rejected, the answer is not JSON.
            RetryableError: AI or Telegram unavailable.
        """
        video = await ctx.download_telegram_file(settings.video.strip())
        frames = [await ctx.keep_image(f) for f in await video_frames(video, settings.frames)]
        note = f"{_FRAMES_NOTE}\n{settings.instruction}".strip()
        photo = settings.model_copy(update={"photos": frames, "instruction": note})
        return await super().run(photo, ctx)
