"""Regular expressions of users in a separate process with a time limit (TZ-controls, этап 6).

``re`` of Python cannot be stopped and holds the interpreter: an expression like ``(a+)+$`` on a
long text would hang the whole executor. The search goes in a child ``python -I`` that is killed
when the time is out; the expression and the text go through stdin as JSON, not as code.
"""

import asyncio
import json
import os
import sys
from typing import Any

from allautimize.application.blocks.base import FatalError

__all__ = ["find_all", "MAX_PATTERN", "MAX_TEXT", "MAX_MATCHES", "SEARCH_TIMEOUT"]

#: int: Longest expression, characters.
MAX_PATTERN = 500
#: int: Longest text searched, characters.
MAX_TEXT = 200_000
#: int: Most matches given back.
MAX_MATCHES = 1000
#: float: Time of a search with the start of the process, seconds.
SEARCH_TIMEOUT = 5.0

#: dict[str, str]: Environment of the child: only what Python needs to start (Windows needs
#: SYSTEMROOT), not the keys and passwords of the executor.
_CHILD_ENV = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "LANG")}

_SCRIPT = r"""
import json, re, sys
task = json.load(sys.stdin)
try:
    pattern = re.compile(task["pattern"], task["flags"])
except re.error as error:
    print(json.dumps({"error": str(error)}))
    raise SystemExit
found = []
for match in pattern.finditer(task["text"]):
    found.append({
        "value": match.group(0),
        "groups": [g if g is not None else "" for g in match.groups()],
        "named": {k: (v if v is not None else "") for k, v in match.groupdict().items()},
    })
    if len(found) >= task["max"]:
        break
print(json.dumps({"matches": found}))  # ASCII: -I ignores PYTHONUTF8
"""


async def find_all(pattern: str, text: str, flags: int) -> list[dict[str, Any]]:
    """All matches of an expression: ``value``, ``groups`` (by number), ``named``.

    Raises:
        FatalError: The expression is wrong or too long, the text is too long, or the search
            did not end in :data:`SEARCH_TIMEOUT`.
    """
    if len(pattern) > MAX_PATTERN:
        raise FatalError(f"Выражение длиннее {MAX_PATTERN} символов")
    if len(text) > MAX_TEXT:
        raise FatalError(f"Текст длиннее {MAX_TEXT} символов")
    task = json.dumps({"pattern": pattern, "flags": flags, "text": text, "max": MAX_MATCHES})
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-c",
        _SCRIPT,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=_CHILD_ENV,  # no secrets of the executor in the child
    )
    try:
        out, _ = await asyncio.wait_for(process.communicate(task.encode()), SEARCH_TIMEOUT)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise FatalError(
            f"Поиск не закончился за {SEARCH_TIMEOUT:g} с: выражение слишком сложное для этого "
            "текста (например, вложенные «+» и «*»)"
        ) from None
    try:
        answer: dict[str, Any] = json.loads(out.decode("utf-8"))
    except ValueError:
        raise FatalError("Поиск по выражению не удался") from None
    if "error" in answer:
        raise FatalError(f"Ошибка в выражении: {answer['error']}")
    matches: list[dict[str, Any]] = answer["matches"]
    return matches
