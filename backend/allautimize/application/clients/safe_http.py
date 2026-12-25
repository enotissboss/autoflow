"""HTTP to addresses users type (the «HTTP-запрос» block, CRM blocks, credential checks).

The requests go out of our server, so without care a schema could read its neighbours:
Postgres, Redis, RabbitMQ, the cloud metadata (SSRF). :class:`SafeHttp`:

- allows only ``http``/``https`` and the ports 80, 443 and 1024–65535;
- resolves the host itself, refuses private, local and service networks, and connects to
  the checked IP (the name is kept for TLS and ``Host``), so DNS cannot change in between;
- follows up to :data:`MAX_REDIRECTS` redirects by hand, checking each one again; secret
  headers do not go to another host;
- reads at most :data:`MAX_RESPONSE` bytes of the answer.

Keep-alive is off: a pooled connection to one IP must not serve another host name.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Iterable
from urllib.parse import urljoin

import httpx

from allautimize.application.blocks.base import FatalError, HttpReply, RetryableError

__all__ = [
    "SafeHttp",
    "HttpReply",
    "public_addresses",
    "MAX_RESPONSE",
    "MAX_REQUEST",
    "SENSITIVE_HEADERS",
]

#: int: Biggest answer read, bytes; the rest is cut off.
MAX_RESPONSE = 2 * 1024 * 1024
#: int: Biggest request body, bytes.
MAX_REQUEST = 1024 * 1024
#: int: Redirects followed.
MAX_REDIRECTS = 3
#: frozenset[str]: Headers that never go to another host after a redirect, nor to the logs.
SENSITIVE_HEADERS = frozenset({"authorization", "cookie", "proxy-authorization", "x-api-key"})
#: str: Our User-Agent.
USER_AGENT = "AutoFlow/1.0 (+https://autoflow)"

#: list: Networks a request never goes to (besides is_private/is_loopback/… of ipaddress).
_BLOCKED = [
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",
        "100.64.0.0/10",  # carrier-grade NAT
        "169.254.0.0/16",  # link-local, cloud metadata
        "192.0.0.0/24",
        "198.18.0.0/15",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "64:ff9b::/96",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
]


def _blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True
    return any(ip in net for net in _BLOCKED if net.version == ip.version)


def _literal(host: str) -> str | None:
    """The host itself if it is an IP address; ``None`` for a name to resolve.

    Raises:
        FatalError: Empty, an internal address, or a local name.
    """
    if not host:
        raise FatalError("Не указан адрес")
    internal = FatalError("Адрес во внутренней сети: такие запросы запрещены")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        lower = host.lower()
        if lower in {"localhost", "localhost.localdomain"} or lower.endswith(
            (".localhost", ".local", ".internal")
        ):
            raise internal from None
        return None
    if _blocked(literal):
        raise internal
    return str(literal)


async def public_addresses(host: str, port: int) -> list[str]:
    """IP addresses of a host if all of them are public.

    Raises:
        FatalError: The host points to a private or service network, or does not exist.
        RetryableError: DNS did not answer.
    """
    host = host.strip().strip("[]")
    literal = _literal(host)
    if literal is not None:
        return [literal]
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.getaddrinfo(host, port, type=socket.SOCK_STREAM), timeout=10
        )
    except socket.gaierror as error:
        raise FatalError(f"Адрес {host} не найден") from error
    except (TimeoutError, OSError) as error:
        raise RetryableError("DNS не ответил") from error
    addresses = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if _blocked(ip):
            raise FatalError("Адрес во внутренней сети: такие запросы запрещены")
        if str(ip) not in addresses:
            addresses.append(str(ip))
    if not addresses:
        raise FatalError(f"Адрес {host} не найден")
    return addresses


def _check_url(url: httpx.URL) -> int:
    """Port of an allowed address.

    Raises:
        FatalError: Not http(s), or a port not allowed.
    """
    if url.scheme not in ("http", "https"):
        raise FatalError("Адрес должен начинаться с http:// или https://")
    if not url.host:
        raise FatalError("В адресе нет сервера")
    port = url.port or (443 if url.scheme == "https" else 80)
    if port not in (80, 443) and not 1024 <= port <= 65535:
        raise FatalError(f"Порт {port} запрещён: можно 80, 443 и 1024–65535")
    return port


class SafeHttp:
    """Requests to addresses from users. One per process (``Scope.APP``)."""

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        """Init.

        Args:
            client: HTTP client (tests pass one with a mock transport).
        """
        self._client = client or httpx.AsyncClient(
            follow_redirects=False,
            trust_env=False,
            limits=httpx.Limits(max_keepalive_connections=0),
            headers={"User-Agent": USER_AGENT},
        )

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: Iterable[tuple[str, str]] | None = None,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        timeout: float = 15.0,
        allowed_host: str | None = None,
        rate: tuple[str, int] | None = None,
    ) -> HttpReply:
        """Send a request to a public address.

        ``rate`` is the service limit of a run (:class:`BoundHttp`); here it is not counted:
        the site makes single requests (checks, lists).

        Args:
            method: HTTP method.
            url: Address.
            params: Query parameters added to the address.
            headers: Headers (secret ones do not follow a redirect to another host).
            content: Body, at most :data:`MAX_REQUEST` bytes.
            timeout: Whole request, seconds.
            allowed_host: A secret of the request may go only to this domain and its
                subdomains (``None`` — any).

        Raises:
            FatalError: Address not allowed, too big a body, too many redirects.
            RetryableError: The service did not answer in time or the connection broke.
        """
        if content is not None and len(content) > MAX_REQUEST:
            raise FatalError("Тело запроса больше 1 МБ")
        target = httpx.URL(url.strip())
        if params:
            target = target.copy_merge_params(list(params))
        sent_headers = dict(headers or {})
        try:
            async with asyncio.timeout(timeout):
                for _ in range(MAX_REDIRECTS + 1):
                    if allowed_host is not None and not _same_site(target.host, allowed_host):
                        raise FatalError(
                            f"Ключ подключения разрешён только для {allowed_host}, "
                            f"а запрос идёт на {target.host}"
                        )
                    reply = await self._once(method, target, sent_headers, content)
                    location = reply.headers.get("location")
                    if reply.status not in (301, 302, 303, 307, 308) or not location:
                        return reply
                    following = httpx.URL(urljoin(str(target), location))
                    if following.host != target.host:
                        sent_headers = {
                            k: v
                            for k, v in sent_headers.items()
                            if k.lower() not in SENSITIVE_HEADERS
                        }
                        allowed_host = None  # the secret stayed behind: any host may answer
                    if reply.status == 303 or (
                        reply.status in (301, 302) and method.upper() == "POST"
                    ):
                        method, content = "GET", None
                    target = following
        except TimeoutError as error:
            raise RetryableError("Сервис не ответил вовремя") from error
        raise FatalError(f"Слишком много перенаправлений (больше {MAX_REDIRECTS})")

    async def _once(
        self, method: str, url: httpx.URL, headers: dict[str, str], content: bytes | None
    ) -> HttpReply:
        """One request without redirects, to a checked IP of the host."""
        port = _check_url(url)
        host = url.host
        ip = (await public_addresses(host, port))[0]
        pinned = url.copy_with(host=ip)
        default_port = 443 if url.scheme == "https" else 80
        sent = {"Host": host if port == default_port else f"{host}:{port}", **headers}
        extensions = {"sni_hostname": host} if url.scheme == "https" else {}
        request = self._client.build_request(
            method.upper(), pinned, headers=sent, content=content, extensions=extensions
        )
        try:
            response = await self._client.send(request, stream=True)
        except httpx.TimeoutException as error:
            raise RetryableError("Сервис не ответил вовремя") from error
        except (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError) as error:
            raise RetryableError(f"Не удалось соединиться с {host}") from error
        except httpx.HTTPError as error:
            raise FatalError(f"Запрос не отправлен: {type(error).__name__}") from error
        try:
            body = bytearray()
            truncated = False
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_RESPONSE:
                    del body[MAX_RESPONSE:]
                    truncated = True
                    break
        except httpx.HTTPError as error:
            raise RetryableError(f"Ответ {host} оборвался") from error
        finally:
            await response.aclose()
        return HttpReply(
            status=response.status_code,
            headers={
                k.lower(): v for k, v in response.headers.items() if k.lower() != "set-cookie"
            },
            content=bytes(body),
            truncated=truncated,
            url=str(url),
        )


def _same_site(host: str, allowed: str) -> bool:
    """``host`` is ``allowed`` or its subdomain."""
    host, allowed = host.lower().rstrip("."), allowed.lower().strip().rstrip(".")
    return host == allowed or host.endswith("." + allowed)
