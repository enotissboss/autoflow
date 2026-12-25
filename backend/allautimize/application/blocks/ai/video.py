"""Frames of a video for the AI (TZ-aurora, этап 12): ``ffprobe`` gives the length, ``ffmpeg`` cuts
evenly spaced frames as JPEG. Both tools come with the ``ffmpeg`` package of the image.

The video is written to a temporary file: an MP4 of a phone keeps its index at the end, a pipe
cannot be read back. Every call has a timeout; a hung process is killed.
"""

import asyncio
import os
import shutil
import tempfile

from allautimize.application.blocks.base import FatalError

__all__ = ["video_frames", "MAX_FRAMES", "MIN_FRAMES"]

MIN_FRAMES, MAX_FRAMES = 2, 8
#: float: Longest wait for one call of ffmpeg or ffprobe, seconds.
_TIMEOUT = 60.0
#: int: Widest frame, pixels: enough for documents, small for the model.
_WIDTH = 1024


async def _run(*args: str) -> bytes:
    """Output of a tool.

    Raises:
        FatalError: No such tool on the server, it failed, or it hung.
    """
    if shutil.which(args[0]) is None:
        raise FatalError(f"На сервере нет {args[0]}: кадры из видео недоступны")
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        out, _ = await asyncio.wait_for(process.communicate(), _TIMEOUT)
    except TimeoutError as error:
        process.kill()
        await process.wait()
        raise FatalError("Видео обрабатывается слишком долго") from error
    if process.returncode != 0:
        raise FatalError("Видео не читается: файл повреждён или это не видео")
    return out


async def video_frames(video: bytes, count: int) -> list[bytes]:
    """``count`` frames (JPEG) spread evenly over the video: not the very start and end.

    Raises:
        FatalError: No ffmpeg, not a video, or it takes too long.
    """
    handle, path = tempfile.mkstemp(suffix=".mp4")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(video)
        length = await _run(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            path,
        )
        try:
            duration = float(length.decode().strip())
        except ValueError as error:
            raise FatalError("У видео нет длительности: это не видео") from error
        frames = []
        for index in range(count):
            moment = duration * (index + 0.5) / count
            frame = await _run(
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                f"{moment:.3f}",
                "-i",
                path,
                "-frames:v",
                "1",
                "-vf",
                f"scale='min({_WIDTH},iw)':-2",
                "-f",
                "image2pipe",
                "-vcodec",
                "mjpeg",
                "-q:v",
                "3",
                "pipe:1",
            )
            if frame:
                frames.append(frame)
        if not frames:
            raise FatalError("Из видео не вырезано ни одного кадра")
        return frames
    finally:
        os.unlink(path)
