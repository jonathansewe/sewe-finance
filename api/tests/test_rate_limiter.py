"""The in-memory limiter's own bookkeeping: idle keys are forgotten, so a
flood of one-off keys (say, many IPs) can't grow memory without bound."""

from app.security.rate_limit import RateLimiter
from tests.conftest import FrozenClock


def test_idle_keys_are_forgotten_once_the_table_is_large(frozen_clock: FrozenClock) -> None:
    limiter = RateLimiter()
    for n in range(10_001):
        limiter.hit(f"ip:{n}", limit=5, window_seconds=60)
    frozen_clock.advance(61)  # every one of those keys is now idle
    limiter.hit("ip:new", limit=5, window_seconds=60)
    assert list(limiter._hits) == ["ip:new"]


def test_active_keys_survive_the_cleanup(frozen_clock: FrozenClock) -> None:
    limiter = RateLimiter()
    for n in range(10_000):
        limiter.hit(f"ip:{n}", limit=5, window_seconds=60)
    frozen_clock.advance(30)
    limiter.hit("ip:busy", limit=5, window_seconds=60)  # 10_001 keys: cleanup runs
    frozen_clock.advance(31)  # the first 10_000 are idle, ip:busy is not
    limiter.hit("ip:other", limit=5, window_seconds=60)
    assert "ip:busy" in limiter._hits and "ip:0" not in limiter._hits
