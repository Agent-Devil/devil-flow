"""How much one address may ask, and how much is answered at once.

A flood from one place must not take the server away from everybody else. Each address may ask QUICK times at once and
then STEADY times a second, which is far more than a full office on one line needs.

Behind a proxy every caller seems to come from the proxy. DEVIL_FLOW_CLIENT_HEADER names the header in which the proxy
puts the real address. It must be one that the proxy always overwrites: a caller can write anything into the others.
When the header is named but missing, nobody is counted, because everyone would then share one count. The same goes for an
address from inside a private network, which is a proxy nobody told us about.
"""
from __future__ import annotations

import ipaddress
import os
import threading
import time

QUICK, STEADY = 300, 20
MOST_ADDRESSES = 10_000
INSIDE = [ipaddress.ip_network(n) for n in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "::1/128", "fc00::/7")]


def address(peer: str, headers) -> str | None:
    """Whom to count this request for, or None for nobody."""
    header = os.environ.get("DEVIL_FLOW_CLIENT_HEADER")
    said = (headers.get(header) or "").strip() if header else peer
    try:
        ip = ipaddress.ip_address(said)
    except ValueError:
        return None
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if any(ip in net for net in INSIDE):
        return None
    return str(ip) if ip.version == 4 else str(ipaddress.ip_network(f"{ip}/64", strict=False))  # one home line has a whole /64


class Crowd:
    def __init__(self, quick: int = QUICK, steady: float = STEADY, now=time.monotonic):
        self.quick, self.steady, self.now = quick, steady, now
        self._left: dict[str, tuple[float, float]] = {}  # address -> (requests left, when that was)
        self._lock = threading.Lock()

    def lets_in(self, who: str | None) -> bool:
        if who is None:
            return True
        with self._lock:
            now = self.now()
            left, since = self._left.pop(who, (self.quick, now))
            left = min(self.quick, left + (now - since) * self.steady)
            self._left[who] = (left - 1 if left >= 1 else left, now)  # moved to the end, so the first one was away longest
            if len(self._left) > MOST_ADDRESSES:
                del self._left[next(iter(self._left))]
            return left >= 1
