from __future__ import annotations

import json
import logging
import re
import sys
import traceback
from functools import lru_cache
from types import TracebackType
from typing import Any, Final, Mapping, TypeAlias

PatternStr: TypeAlias = re.Pattern[str]


def _compile(pattern: str) -> PatternStr:
    """
    Compile a regex pattern with Unicode and ignore-case flags.

    Args:
        pattern (str): The regex pattern to compile.

    Returns:
        PatternStr: A compiled regex pattern.
    """
    return re.compile(pattern, re.U | re.I)


class DynamicFormatter(logging.Formatter):
    """
    Delegates to JsonFormatter or HumanFormatter based on the ENVIRONMENT env var.

    If ENVIRONMENT=="DEV", uses HumanFormatter; otherwise JsonFormatter.
    """

    def __init__(self) -> None:
        super().__init__()
        self._delegate = JsonFormatter()

    def format(self, record: logging.LogRecord) -> str:
        return self._delegate.format(record)

    def formatException(
        self,
        exc_info: (  # type: ignore
            tuple[type[BaseException], BaseException, TracebackType] | tuple[None, None, None]
        ),
    ) -> str:
        """
        Delegate exception formatting to the underlying formatter.

        Args:
            exc_info: The exc_info tuple (type, value, traceback), or (None, None, None).

        Returns:
            The formatted exception string.
        """
        # HumanFormatter and JsonFormatter both implement formatException with that signature
        return self._delegate.formatException(exc_info)


class DataMasker:
    """
    Masks sensitive data in log strings using pre-defined regex patterns.

    Attributes:
        DEFAULT_PATTERNS (Mapping[str, str]): Default regexes for masking.
        _regexes (tuple[PatternStr, ...]): Compiled regex patterns.
    """

    DEFAULT_PATTERNS: Final[Mapping[str, str]] = {
        "email": r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",
        "phone": r"\b\d{10,15}\b",
        "card": r"\b(?:\d[ -]*?){13,16}\b",
        "telegram": r"@\w+",
        "bid": r"\bBID-\d+\b",
    }

    def __init__(self, patterns: Mapping[str, str] | None = None) -> None:
        """
        Initialize DataMasker with optional custom patterns.

        Args:
            patterns (Mapping[str, str] | None): Custom regex patterns to use instead of defaults.
        """
        regexes = (patterns or self.DEFAULT_PATTERNS).values()
        self._regexes: tuple[PatternStr, ...] = tuple(_compile(p) for p in regexes)

    def mask(self, text: str) -> str:
        """
        Replace sensitive data in the input text with a placeholder.

        Args:
            text (str): The text to mask.

        Returns:
            str: The masked text.
        """
        for rx in self._regexes:
            text = rx.sub("[PRIVATE]", text)
        return text


_MASKER = DataMasker()

_APPLICATION_PREFIXES: Final[tuple[str, ...]] = (
    "app.",
    "allautimize.",
    "uvicorn.access",
)


class JsonFormatter(logging.Formatter):
    """
    Formatter that outputs log records as compact JSON with masked exceptions.

    Attributes:
        _mapping (Mapping[str, str]): Mapping of JSON keys to record attributes.
    """

    def __init__(self) -> None:
        """
        Initialize the JSON formatter with a timestamp format.
        """
        super().__init__(datefmt="%Y-%m-%dT%H:%M:%S")
        self._mapping: Final[Mapping[str, str]] = {
            "timestamp": "asctime",
            "level": "levelname",
            "message": "message",
            "origin": "origin",
            "logger": "name",
            "file": "filename",
            "func": "funcName",
            "line": "lineno",
            "process": "process",
            "extra": "extra",
        }

    def format(self, record: logging.LogRecord) -> str:
        """
        Format a LogRecord as a JSON string, masking sensitive data and structuring exceptions.

        Args:
            record (logging.LogRecord): The log record to format.

        Returns:
            str: A JSON-formatted string representing the log record.
        """
        record.message = _MASKER.mask(record.getMessage())
        if "asctime" in self._mapping.values():
            record.asctime = self.formatTime(record, self.datefmt)  # type: ignore[attr-defined]
        record.origin = (
            "app" if any(record.name.startswith(p) for p in _APPLICATION_PREFIXES) else "lib"
        )
        payload: dict[str, Any] = {
            key: record.__dict__.get(val, "")
            for key, val in self._mapping.items()
            if key != "extra"
        }
        # Code logs context as ``extra={"context": {...}}`` (CLAUDE.md §6.2): the logging
        # module puts it into ``record.context``. ``record.extra`` is kept for old calls.
        raw_extra = record.__dict__.get("context", record.__dict__.get("extra"))
        payload["extra"] = raw_extra if isinstance(raw_extra, dict) else {}
        if record.exc_info and record.exc_info[1] is not None:
            et, ev, tb = record.exc_info
            full_tb = "".join(traceback.format_exception(et, ev, tb))
            payload["exception"] = {
                "type": et.__name__ if hasattr(et, "__name__") else str(et),
                "message": str(ev),
                "trace": _MASKER.mask(full_tb),
            }
        return json.dumps(payload, default=str, ensure_ascii=False)


class HumanFormatter(logging.Formatter):
    """
    Human-friendly formatter for development environment.
    """

    def __init__(self) -> None:
        """
        Initialize the human-friendly formatter with a readable format.
        """
        super().__init__(
            "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    def formatException(self, ei: tuple[type, BaseException, Any]) -> str:  # type: ignore
        """
        Return the full exception traceback without masking.

        Args:
            ei (tuple[type, BaseException, Any]): Exception info tuple.

        Returns:
            str: The formatted traceback.
        """
        return "".join(traceback.format_exception(*ei))  # type: ignore


@lru_cache(maxsize=1)
def _get_json_handler() -> logging.Handler:
    """
    Create or return a cached JSON log handler.

    Returns:
        logging.Handler: The JSON handler for production logging.
    """
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    handler._structured = True  # type: ignore
    return handler


@lru_cache(maxsize=1)
def _get_human_handler() -> logging.Handler:
    """
    Create or return a cached human-friendly log handler.

    Returns:
        logging.Handler: The human-friendly handler for development logging.
    """
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(HumanFormatter())
    handler._structured = True  # type: ignore
    return handler


def _configure_root(level: int | str | None = None) -> None:
    """
    Configure the root logger with the appropriate handler based on the environment.
    If handlers are already present (e.g., via logging.yaml), skip adding handlers.

    Args:
        level (int | str | None): The logging level to set. Defaults to INFO.
    """
    root = logging.getLogger()
    # httpx logs every request with its full URL at INFO, and some APIs take the key in the query
    # string (Etherscan ``apikey=``): secrets must never reach the logs.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # If handlers already exist (e.g., from dictConfig/logging.yaml), leave them intact
    if root.handlers:
        root.setLevel(level or logging.INFO)
        logging.captureWarnings(True)
        return

    # No existing handlers: attach based on environment
    root.addHandler(_get_json_handler())
    root.setLevel(level or logging.INFO)
    logging.captureWarnings(True)


@lru_cache(maxsize=None)
def get_logger(name: str | None = None) -> logging.Logger:
    """
    Return a configured logger instance with JSON or human formatting.

    Args:
        name (str | None): The name of the logger. Uses module name if None.

    Returns:
        logging.Logger: The configured logger.
    """
    _configure_root()
    log = logging.getLogger(name or __name__)
    log.propagate = True
    return log
