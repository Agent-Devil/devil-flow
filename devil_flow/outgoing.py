"""Web calls that flows make. Python's own urlopen is too trusting for an address that comes out of a flow:

* it opens file:///..., so a flow could read the server's own files, its keys included. Only http and https are allowed.
* after a redirect it sends the login key along, also to a stranger. Here a redirect to another host, port or scheme
  gets no headers but Accept, and one from https to http is refused.
* it turns a redirected write into a read. The other system never sees the write, answers 200, and we would record it as
  done. Here a write is never redirected.
* it reads an answer of any size into memory, and waits for ever when it comes in drop by drop.
* it calls the address where cloud servers hand out their own keys (169.254.169.254 and the like). The check is made on
  the open connection, before anything is sent, so a name that leads there is caught too.

* it calls addresses inside our own network. Here only those of the networks named in DEVIL_FLOW_PRIVATE_OK are called, for
  a client's system that really is there: "10.0.5.0/24, 127.0.0.1". Without it, none is. A site on the internet may never
  send us on to one, and DEVIL_FLOW_ONLY_PUBLIC=on refuses them all whatever is named.
"""
from __future__ import annotations

import datetime as dt
import http.client
import ipaddress
import os
import re
import socket
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

BIGGEST = 20_000_000  # bytes of one answer
LONGEST_ANSWER = 300  # seconds for one answer to come in
LONGEST_WAIT = 3600  # however long the other side asks us to wait
CLOUD_KEYS = {ipaddress.ip_address("fd00:ec2::254"), ipaddress.ip_address("fd20:ce::254")}  # AWS and Google over IPv6


class NotAllowed(Exception):
    """This address is not one a flow may call. Nothing was sent."""


class TooBig(Exception):
    """The answer is larger than BIGGEST. The request itself went through."""


def _origin(url: str) -> tuple:
    p = urlsplit(url)
    return p.scheme, p.hostname, p.port or {"http": 80, "https": 443}.get(p.scheme)


STAND_INS: set[tuple[str, int]] = set()  # (address, port) of practice worlds in this very program (practice.py): nothing real is there


def _named(ip, port: int) -> bool:
    """Is it in a network that this server's settings let flows call? A spelling mistake there stops the call."""
    if (str(ip), port) in STAND_INS:
        return True
    if os.environ.get("DEVIL_FLOW_ONLY_PUBLIC") == "on":
        return False
    for part in os.environ.get("DEVIL_FLOW_PRIVATE_OK", "").split(","):
        if part.strip():
            try:
                net = ipaddress.ip_network(part.strip())
            except ValueError:
                raise NotAllowed("DEVIL_FLOW_PRIVATE_OK has something in it that is not a network") from None
            if ip.version == net.version and ip in net:
                return True
    return False


class _Trail:
    """The connections of one call: the first, and one more for each redirect."""

    def __init__(self, public: bool = False):
        self.began_outside = public

    def check(self, sock, proxy: bool = False) -> None:
        """`proxy`: then the open connection leads only to the proxy, and it decides where it may go from there."""
        try:
            host, port = sock.getpeername()[:2]
            ip = ipaddress.ip_address(str(host).split("%")[0])
        except (OSError, ValueError, IndexError):
            return  # not an internet connection
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_link_local or ip in CLOUD_KEYS or (not ip.is_global and not proxy and (self.began_outside or not _named(ip, port))):
            sock.close()
            raise NotAllowed(f"it leads to {ip}, an address inside a private network")
        self.began_outside = self.began_outside or ip.is_global and not proxy


def _proxy(conn) -> bool:
    """Does this connection go to the proxy of this server? Asked for each one, because no_proxy lets some go direct."""
    if getattr(conn, "_tunnel_host", None):
        return True  # https through a proxy
    a = urllib.request.getproxies().get("http") or ""
    a = urlsplit(a if "://" in a else "//" + a)
    return isinstance(conn, http.client.HTTPConnection) and not isinstance(conn, http.client.HTTPSConnection) and \
        (conn.host, conn.port) == (a.hostname, a.port or 80)


def _watched(base: type, trail: _Trail) -> type:
    class Watched(base):
        def connect(self):
            super().connect()
            trail.check(self.sock, _proxy(self))
    return Watched


class _HttpHandler(urllib.request.HTTPHandler):
    def __init__(self, trail):
        super().__init__()
        self.kind = _watched(http.client.HTTPConnection, trail)

    def http_open(self, req):
        return self.do_open(self.kind, req)


class _HttpsHandler(urllib.request.HTTPSHandler):
    def __init__(self, trail):
        super().__init__()
        self.kind = _watched(http.client.HTTPSConnection, trail)

    def https_open(self, req):
        return self.do_open(self.kind, req, context=self._context)


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.get_method() not in ("GET", "HEAD"):
            return None  # the caller sees the 3xx itself
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None
        old_origin, new_origin = _origin(req.full_url), _origin(newurl)
        if old_origin[0] == "https" and new_origin[0] != "https":
            raise NotAllowed(f"{old_origin[1]} sent us on to an address without encryption")
        made_safe = old_origin == ("http", new_origin[1], 80) and new_origin[::2] == ("https", 443)
        if old_origin != new_origin and not made_safe:
            new.headers = {k: v for k, v in new.headers.items() if k.lower() == "accept"}
            new.unredirected_hdrs = {}
        return new


def _opener(public: bool = False) -> urllib.request.OpenerDirector:
    o = urllib.request.OpenerDirector()  # not build_opener(): it adds handlers for files and ftp
    trail = _Trail(public)
    for h in (urllib.request.ProxyHandler(), urllib.request.UnknownHandler(), _HttpHandler(trail), _HttpsHandler(trail), _Redirect(),
              urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        o.add_handler(h)
    return o


def shown(url: str) -> str:
    """`url` as it may stand in an error text: without the parts that can carry a key (name and password, query, fragment)."""
    head, more = re.match(r"([^?#]*)(.*)", str(url), re.S).groups()
    return re.sub(r"//[^/]*@", "//", head)[:200] + ("?..." if more else "")


def with_query(url: str, query: dict | None) -> str:
    """`url` with these values added, each written so that it can only be a value. None is left out."""
    pairs = {k: str(v).lower() if isinstance(v, bool) else v for k, v in (query or {}).items() if v is not None}
    if not pairs:
        return url
    head, mark, tail = url.partition("#")
    return head + ("&" if "?" in head else "?") + urlencode(pairs, doseq=True) + mark + tail


def set_query(url: str, name: str, value) -> str:
    """`url` with this one value put in, in place of an earlier value of the same name."""
    p = urlsplit(url)
    pairs = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k != name]
    return urlunsplit(p._replace(query=urlencode(pairs + [(name, value)])))


def next_page(url: str, headers) -> str | None:
    """The address in `Link: <...>; rel="next"` (RFC 8288), which is how many APIs say that there is more."""
    for value in headers.get_all("Link") or []:
        for target, about in re.findall(r"<([^>]*)>((?:[^\",]|\"[^\"]*\")*)", value):
            said = {k.lower(): quoted or plain for k, quoted, plain in re.findall(r";\s*([\w*-]+)\s*=\s*(?:\"([^\"]*)\"|([^\s;,\"]+))", about)}
            if "next" in said.get("rel", "").lower().split():
                return urljoin(url, target)
    return None


def kept_safe(now: str, before: str) -> str:
    """`now` with https when only that is missing: a site behind a proxy often doesn't know that it is reached over https."""
    a, b = urlsplit(now), urlsplit(before)
    return urlunsplit(a._replace(scheme="https", netloc=b.netloc)) if (a.scheme, b.scheme, a.netloc) == ("http", "https", b.netloc) else now


def same_place(a: str, b: str) -> bool:
    """Whether both addresses are on the same server, so that a key meant for one may go to the other."""
    try:
        return _origin(a) == _origin(b)
    except ValueError:
        return False


def call(method: str, url: str, headers: dict, data: bytes | None, timeout: float, longest: float | None = None) -> tuple[int, bytes]:
    """`fetch` for callers that need only (status, body)."""
    status, _, body = fetch(method, url, headers, data, timeout, longest=longest)
    return status, body


def usable(url: str) -> None:
    """Raises NotAllowed for what can't be an address of the web, before anybody is called."""
    try:
        p = urlsplit(url)
        p.port  # noqa: B018 - reading it checks it
    except ValueError as e:
        raise NotAllowed(f"it is not a valid address ({e})") from None
    if p.scheme not in ("http", "https") or not p.hostname:
        raise NotAllowed("the address must start with http:// or https:// and name a host")
    if re.search(r"[\x00-\x20\x7f]", url):
        raise NotAllowed("it is not a valid address (it has a space or a line break in it; put values in query)")
    try:
        ip = ipaddress.ip_address(p.hostname)
    except ValueError:
        try:
            p.hostname.encode("idna")
        except UnicodeError:
            raise NotAllowed("it is not a valid address (the name of the site can't be written like that)") from None
        return  # a name
    if ip.is_link_local or ip in CLOUD_KEYS:
        raise NotAllowed(f"{ip} is the inside of the server's own network")


def look_up(url: str) -> None:
    """For a library that makes its own connections: raises NotAllowed when the name leads inside now. Weaker than the check on
    the open connection, because the name could lead somewhere else a moment later."""
    usable(url)
    p = urlsplit(url)
    try:
        found = socket.getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        return  # the library will say so
    for f in found:
        ip = ipaddress.ip_address(f[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_link_local or ip in CLOUD_KEYS or not ip.is_global and not _named(ip, f[4][1]):
            raise NotAllowed(f"it leads to {ip}, an address inside a private network")


def written(url: str) -> str:
    """`url` with letters outside English as the web writes them: /चाय.jpg becomes /%E0%A4%9A.... Raises NotAllowed for a host that can't be."""
    usable(url)
    if url.isascii():
        return url
    p = urlsplit(url)
    host = p.hostname
    if not host.isascii():
        host = host.encode("idna").decode()
    at = p.netloc.rpartition("@")[0]
    place = (f"{quote(at, safe=':%')}@" if at else "") + (f"[{host}]" if ":" in host else host) + (f":{p.port}" if p.port else "")
    path, query, mark = (quote(part, safe="!$&'()*+,;=:@/?%~[]|") for part in (p.path, p.query, p.fragment))
    return urlunsplit((p.scheme, place, path, query, mark))


def said(e: urllib.error.HTTPError, most: int) -> bytes:
    """What the other side wrote with its refusal. Nothing, when it stopped in the middle of that too."""
    try:
        return e.read(most)
    except (OSError, http.client.HTTPException):
        return b""


def fetch(method: str, url: str, headers: dict, data: bytes | None, timeout: float, public: bool = False, longest: float | None = None,
          first: int | None = None):
    """(status, headers, body). `public`: the address must be on the internet, for a link that somebody typed in.
    `longest`: seconds for the whole of it, instead of LONGEST_ANSWER for the answer. `first`: only so many bytes of a
    large file, the rest is not loaded. Raises
    HTTPError for 3xx, 4xx and 5xx, NotAllowed, TooBig, or OSError when it can't connect."""
    url = written(url)
    try:
        return _fetch(method, url, headers, data, timeout, public, longest, first)
    except http.client.HTTPException as e:  # nonsense, or it stopped in the middle
        raise ConnectionError(f"the answer could not be read ({type(e).__name__})") from None


def _fetch(method, url, headers, data, timeout, public, longest, first):
    began = time.monotonic()
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with _opener(public).open(req, timeout=timeout) as resp:
        body, end = bytearray(), began + longest if longest else time.monotonic() + max(timeout, LONGEST_ANSWER)
        while chunk := resp.read1(65536):
            body += chunk
            if first and len(body) >= first:
                return resp.status, resp.headers, bytes(body[:first])
            if len(body) > BIGGEST:
                raise TooBig(f"the answer is larger than {BIGGEST // 1_000_000} MB")
            if time.monotonic() > end:  # `timeout` is only for each wait, and a drop now and then would go on for ever
                raise TimeoutError("the answer came too slowly")
        if resp.length:  # read1 does not say so itself
            raise ConnectionError("the connection broke in the middle of the answer")
        return resp.status, resp.headers, bytes(body)


def wait_asked(headers, now: float) -> float | None:
    """Seconds the other side asks us to wait (Retry-After: a number, or a date), at most LONGEST_WAIT."""
    raw = ((headers.get("Retry-After") if headers else None) or "").strip()
    if raw.isdecimal():
        return float(min(int(raw), LONGEST_WAIT))
    try:
        at = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=dt.timezone.utc)
    return max(0.0, min(at.timestamp() - now, LONGEST_WAIT))
