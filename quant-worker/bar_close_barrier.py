from dataclasses import dataclass, field
import time
from typing import Dict, List, Optional, Set, Tuple


@dataclass
class PendingBarrier:
    strategy_code: str
    interval: str
    open_time: int
    close_time: int
    expected_symbols: Set[str]
    arrived_symbols: Set[str] = field(default_factory=set)
    first_seen_monotonic: float = 0.0
    timeout_sec: float = 3.0


@dataclass(frozen=True)
class BarrierTrigger:
    strategy_code: str
    interval: str
    open_time: int
    close_time: int
    arrived_symbols: Set[str]
    expected_count: int
    reason: str  # "COMPLETE" | "TIMEOUT"


class BarCloseBarrier:
    """
    Gom các nến chốt từ Kafka `market.candles` theo từng (strategy_code, interval, open_time).
    - Kích hoạt NGAY LẬP TỨC khi đủ 100% symbol thuộc Universe của chiến lược ("COMPLETE").
    - Hoặc kích hoạt khi hết thời gian chờ `timeout_sec` (mặc định 3.0s) kể từ nến đầu tiên ("TIMEOUT"),
      đảm bảo 1 đồng coin bị trễ/tạm ngưng không làm treo cả danh mục.
    - Bảo đảm At-Most-Once: các nến đến muộn sau khi barrier đã kích hoạt sẽ bị bỏ qua an toàn.
    """

    def __init__(self, max_fired_history: int = 2000) -> None:
        self._pending: Dict[Tuple[str, str, int], PendingBarrier] = {}
        self._fired: Dict[Tuple[str, str, int], None] = {}
        self._max_fired_history = max_fired_history

    def record_arrival(
        self,
        strategy_code: str,
        interval: str,
        open_time: int,
        close_time: int,
        symbol: str,
        expected_symbols: Set[str],
        timeout_sec: float = 3.0,
        now_monotonic: Optional[float] = None,
    ) -> Optional[BarrierTrigger]:
        if not expected_symbols:
            return None

        upper_sym = symbol.upper()
        if upper_sym not in expected_symbols:
            return None

        key = (strategy_code, interval, int(open_time))
        if key in self._fired:
            return None

        now = time.monotonic() if now_monotonic is None else now_monotonic
        entry = self._pending.get(key)
        if entry is None:
            entry = PendingBarrier(
                strategy_code=strategy_code,
                interval=interval,
                open_time=int(open_time),
                close_time=int(close_time),
                expected_symbols=set(expected_symbols),
                first_seen_monotonic=now,
                timeout_sec=float(timeout_sec),
            )
            self._pending[key] = entry

        entry.arrived_symbols.add(upper_sym)
        if close_time > entry.close_time:
            entry.close_time = int(close_time)

        if entry.arrived_symbols >= entry.expected_symbols:
            del self._pending[key]
            self._mark_fired(key)
            return BarrierTrigger(
                strategy_code=entry.strategy_code,
                interval=entry.interval,
                open_time=entry.open_time,
                close_time=entry.close_time,
                arrived_symbols=set(entry.arrived_symbols),
                expected_count=len(entry.expected_symbols),
                reason="COMPLETE",
            )

        return None

    def collect_timed_out(
        self,
        now_monotonic: Optional[float] = None,
    ) -> List[BarrierTrigger]:
        now = time.monotonic() if now_monotonic is None else now_monotonic
        triggers: List[BarrierTrigger] = []
        expired_keys: List[Tuple[str, str, int]] = []

        for key, entry in self._pending.items():
            if now - entry.first_seen_monotonic >= entry.timeout_sec:
                expired_keys.append(key)
                triggers.append(
                    BarrierTrigger(
                        strategy_code=entry.strategy_code,
                        interval=entry.interval,
                        open_time=entry.open_time,
                        close_time=entry.close_time,
                        arrived_symbols=set(entry.arrived_symbols),
                        expected_count=len(entry.expected_symbols),
                        reason="TIMEOUT",
                    )
                )

        for key in expired_keys:
            del self._pending[key]
            self._mark_fired(key)

        return triggers

    def pending_count(self) -> int:
        return len(self._pending)

    def _mark_fired(self, key: Tuple[str, str, int]) -> None:
        self._fired[key] = None
        if len(self._fired) > self._max_fired_history:
            oldest = next(iter(self._fired))
            del self._fired[oldest]
