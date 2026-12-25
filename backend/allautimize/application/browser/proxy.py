"""Checking proxy of Chromium: a page never reaches the internal network of the server.

Chromium of the ``browser`` process sends every request through this proxy, ``localhost`` too
(``--proxy-bypass-list=<-loopback>``): the address of a step, redirects, pictures, scripts,
fetch and WebSocket of the page. The proxy resolves the host itself by
``clients.safe_http.public_addresses`` and connects to the checked IP, so a DNS answer cannot
change between the check and the connection — the same guarantee as «HTTP-запрос».

- ``CONNECT host:port`` (https, wss) — a tunnel after the check;
- ``GET http://host/…`` (plain http) — one request per connection (``Connection: close``), so a
  kept-alive connection to one checked host never serves another one.
"""

import asyncio
import contextlib
import socket
import time
from urllib.parse import urlsplit

from allautimize.application.blocks.base import BlockError
from allautimize.application.clients.safe_http import public_addresses
from allautimize.core.logger import get_logger

__all__ = ["EgressProxy", "BLOCKED", "DENIED_HEADER"]

logger = get_logger(__name__)

#: str: Reason of a denial when the address is in the internal network.
BLOCKED = "Адрес недоступен: внутренняя сеть"
#: str: Header of a refusal of the proxy itself. For plain http Chromium shows the refusal as the
#: answer of the site, so a step tells it from a real 403 of a site by this header.
DENIED_HEADER = "X-AutoFlow-Proxy"
#: int: Longest head of a request, bytes.
_MAX_HEAD = 64 * 1024
#: float: Timeout of reading the head of a request and of connecting, seconds.
_TIMEOUT = 15.0
#: int: Denials remembered for the steps (host → reason).
_MAX_DENIALS = 500
#: float: How long a denial is remembered, seconds.
_DENIAL_TTL = 300.0
#: frozenset[str]: Request headers that stay with the proxy.
_HOP_HEADERS = frozenset({"proxy-connection", "proxy-authorization", "connection", "keep-alive"})


def _port_allowed(port: int) -> bool:
    """Ports of :class:`SafeHttp`: 80, 443 and 1024–65535."""
    return port in (80, 443) or 1024 <= port <= 65535


class _Denied(Exception):
    """The address may not be opened; the text is for the user."""


class EgressProxy:
    """HTTP proxy on ``127.0.0.1`` inside the ``browser`` container."""

    def __init__(self, port: int, allowed_private: frozenset[str]) -> None:
        """Init.

        Args:
            port: Port on ``127.0.0.1``.
            allowed_private: Host names opened even in the internal network (the acceptance
                stand only).
        """
        self.port = port
        self._allowed_private = frozenset(host.lower() for host in allowed_private)
        self._server: asyncio.Server | None = None
        self._denials: dict[str, tuple[str, float]] = {}

    async def start(self) -> None:
        """Listen on ``127.0.0.1``."""
        self._server = await asyncio.start_server(
            self._handle, "127.0.0.1", self.port, limit=_MAX_HEAD
        )
        logger.info("Browser proxy started.", extra={"context": {"port": self.port}})

    async def stop(self) -> None:
        """Stop listening."""
        if self._server is not None:
            self._server.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._server.wait_closed(), 5)
            self._server = None

    def denial(self, host: str) -> str | None:
        """Why the proxy refused a host lately (for the error of a step); ``None`` — it did not."""
        found = self._denials.get(host.lower())
        if found is None or time.monotonic() - found[1] > _DENIAL_TTL:
            return None
        return found[0]

    def _deny(self, host: str, reason: str) -> None:
        if len(self._denials) >= _MAX_DENIALS:
            self._denials.clear()
        self._denials[host.lower()] = (reason, time.monotonic())

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """One connection of Chromium."""
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), _TIMEOUT)
            await self._serve(head, reader, writer)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, TimeoutError):
            pass
        except ConnectionError:
            pass
        except Exception:  # boundary: one bad connection must not stop the proxy
            logger.exception("Browser proxy connection failed.")
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _serve(
        self, head: bytes, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) != 3:
            await _answer(writer, 400, "Bad Request")
            return
        method, target, version = parts
        if method.upper() == "CONNECT":
            host, _, port_text = target.rpartition(":")
            host = host.strip("[]")
            if not host or not port_text.isdigit():
                await _answer(writer, 400, "Bad Request")
                return
            upstream = await self._open(host, int(port_text), writer)
            if upstream is None:
                return
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
            await _pipe(reader, writer, *upstream)
            return
        url = urlsplit(target)
        if url.scheme != "http" or not url.hostname:
            await _answer(writer, 400, "Bad Request")
            return
        upstream = await self._open(url.hostname, url.port or 80, writer)
        if upstream is None:
            return
        path = url.path or "/"
        if url.query:
            path += "?" + url.query
        headers = [line for line in lines[1:] if line]
        upgrade = any(line.lower().startswith("upgrade:") for line in headers)
        kept = [
            line
            for line in headers
            if line.split(":", 1)[0].strip().lower() not in _HOP_HEADERS
            or (upgrade and line.lower().startswith("connection:"))
        ]
        if not upgrade:
            kept.append("Connection: close")
        request = "\r\n".join([f"{method} {path} {version}", *kept, "", ""]).encode("latin-1")
        upstream[1].write(request)
        await upstream[1].drain()
        await _pipe(reader, writer, *upstream)

    async def _open(
        self, host: str, port: int, writer: asyncio.StreamWriter
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter] | None:
        """Connection to a checked address; ``None`` — refused (the answer is sent)."""
        try:
            addresses = await self._addresses(host, port)
        except _Denied as denied:
            self._deny(host, str(denied))
            logger.info("Browser proxy refused an address.", extra={"context": {"host": host}})
            await _answer(writer, 403, "Forbidden", f"{DENIED_HEADER}: denied\r\n")
            return None
        for address in addresses:
            try:
                return await asyncio.wait_for(asyncio.open_connection(address, port), _TIMEOUT)
            except (OSError, TimeoutError):
                continue
        await _answer(writer, 502, "Bad Gateway")
        return None

    async def _addresses(self, host: str, port: int) -> list[str]:
        """IPs of a host the page may reach.

        Raises:
            _Denied: A port not allowed, an internal address, no such host.
        """
        if not _port_allowed(port):
            raise _Denied(f"Порт {port} запрещён: можно 80, 443 и 1024–65535")
        if host.lower() in self._allowed_private:
            infos = await asyncio.get_running_loop().getaddrinfo(
                host, port, type=socket.SOCK_STREAM
            )
            return list(dict.fromkeys(str(info[4][0]) for info in infos))
        try:
            return await public_addresses(host, port)
        except BlockError as error:
            reason = BLOCKED if "внутренней сети" in error.message else error.message
            raise _Denied(reason) from error


async def _answer(
    writer: asyncio.StreamWriter, status: int, reason: str, headers: str = ""
) -> None:
    """A short answer of the proxy itself (``headers`` — extra lines ending with CRLF)."""
    head = f"HTTP/1.1 {status} {reason}\r\n{headers}Content-Length: 0\r\nConnection: close\r\n\r\n"
    writer.write(head.encode())
    with contextlib.suppress(ConnectionError):
        await writer.drain()


async def _pipe(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    upstream_reader: asyncio.StreamReader,
    upstream_writer: asyncio.StreamWriter,
) -> None:
    """Copy bytes both ways until one side closes."""

    async def copy(source: asyncio.StreamReader, target: asyncio.StreamWriter) -> None:
        with contextlib.suppress(ConnectionError):
            while data := await source.read(65536):
                target.write(data)
                await target.drain()

    tasks = [
        asyncio.create_task(copy(client_reader, upstream_writer)),
        asyncio.create_task(copy(upstream_reader, client_writer)),
    ]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        upstream_writer.close()
        with contextlib.suppress(Exception):
            await upstream_writer.wait_closed()
