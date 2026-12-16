from dataclasses import dataclass, field
from decimal import Decimal, ROUND_DOWN
import importlib.util
import json
import logging
import math
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from candle_buffer import CandleBuffer

logger = logging.getLogger(__name__)
EPS = 1e-12


@dataclass(frozen=True)
class StrategyComponentSpec:
    id: str
    processor: str
    weight: Optional[float] = None
    params: Dict[str, Any] = field(default_factory=dict)
    transforms: List[Dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class PortfolioStrategySpec:
    strategy_code: str
    enabled: bool
    mode: str  # "SPOT_LONG_ONLY" | "FUTURES_LONG_SHORT"
    universe: str
    interval: str
    components: List[StrategyComponentSpec]
    max_weight: float = 1.0
    barrier_timeout_sec: float = 3.0
    min_bars_required: int = 30


def load_portfolio_strategies(config_path: str) -> List[PortfolioStrategySpec]:
    if not config_path or not os.path.exists(config_path):
        return []

    with open(config_path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)

    specs: List[PortfolioStrategySpec] = []
    for item in raw.get("strategies", []):
        if not item.get("enabled", True):
            continue
        components = [
            StrategyComponentSpec(
                id=str(c["id"]),
                processor=str(c["processor"]),
                weight=float(c["weight"]) if c.get("weight") is not None else None,
                params=dict(c.get("params") or {}),
                transforms=list(c.get("transforms") or []),
            )
            for c in item.get("components", [])
        ]
        if not components:
            continue

        specs.append(
            PortfolioStrategySpec(
                strategy_code=str(item["strategyCode"]),
                enabled=bool(item.get("enabled", True)),
                mode=str(item.get("mode", "SPOT_LONG_ONLY")),
                universe=str(item.get("universe", "TOP30")).upper(),
                interval=str(item.get("interval", "1h")),
                components=components,
                max_weight=float(item.get("maxWeight", 1.0)),
                barrier_timeout_sec=float(item.get("barrierTimeoutSec", 3.0)),
                min_bars_required=int(item.get("minBarsRequired", 30)),
            )
        )

    return specs


class _BuiltinMomentumAlpha:
    """
    Alpha mẫu tích hợp sẵn (không cần C-extension TA-Lib) để chạy kiểm chứng E2E:
    Tính momentum lợi nhuận trong `lookback` bar gần nhất trên các mã hợp lệ.
    """

    def create(self, global_data: dict, xml_node: dict) -> None:
        self.lookback = int(xml_node.get("lookback", 12))
        self.close = global_data["close"]
        univ_key = xml_node.get("universe", "ALL")
        self.valid = global_data[univ_key]

    def generate(self, di: int) -> None:
        if di < self.lookback:
            self.alpha[:] = 0.0
            return
        for ii in range(len(self.alpha)):
            if not self.valid[di][ii]:
                self.alpha[ii] = 0.0
                continue
            cur = float(self.close[di][ii])
            prev = float(self.close[di - self.lookback][ii])
            if math.isfinite(cur) and math.isfinite(prev) and prev > EPS:
                self.alpha[ii] = (cur - prev) / prev
            else:
                self.alpha[ii] = 0.0


class BQSimModuleLoader:
    """
    Nạp động các module Alpha & Transform trực tiếp từ repo BQSim (không copy-paste logic).
    """

    def __init__(self, bqsim_path: str = "") -> None:
        self.bqsim_path = os.path.abspath(bqsim_path) if bqsim_path else ""
        self._cache: Dict[str, Any] = {}
        if self.bqsim_path and self.bqsim_path not in sys.path:
            sys.path.insert(0, self.bqsim_path)

    def _resolve_path(self, processor: str) -> str:
        if os.path.isabs(processor):
            return processor
        if self.bqsim_path:
            return os.path.abspath(os.path.join(self.bqsim_path, processor))
        return os.path.abspath(processor)

    def load_class(self, processor: str, class_name: str):
        if processor == "builtin:momentum" and class_name == "Alpha":
            return _BuiltinMomentumAlpha

        full_path = self._resolve_path(processor)
        cache_key = f"{full_path}::{class_name}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        if not os.path.exists(full_path):
            raise FileNotFoundError(
                f"BQSim processor not found: {full_path} (BQSIM_PATH={self.bqsim_path})"
            )

        mod_name = f"bqsim_dyn_{abs(hash(full_path))}"
        spec = importlib.util.spec_from_file_location(mod_name, full_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load module spec from {full_path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        cls = getattr(module, class_name)
        self._cache[cache_key] = cls
        return cls


def build_panel_global_data(
    buffer: CandleBuffer,
    tickers: Sequence[str],
    interval: str,
    universe_name: str,
) -> Optional[dict]:
    """
    Chuyển dữ liệu từ CandleBuffer sang ma trận 2D `global_data` đúng chuẩn 1:1 của BQSim:
    - shape (T, K): T = số cây nến đã căn chỉnh theo openTime, K = số đồng coin trong Universe.
    - Cung cấp đầy đủ: dates, tickers, open, high, low, close, volume, return, ALL, <universe_name>, end_sim_di.
    """
    upper_tickers = [t.upper() for t in tickers]
    if not upper_tickers:
        return None

    series_map: Dict[str, Dict[int, dict]] = {}
    all_open_times = set()

    for sym in upper_tickers:
        arr = buffer.to_numpy(sym, interval)
        if arr is None or len(arr) == 0:
            series_map[sym] = {}
            continue
        sym_rows: Dict[int, dict] = {}
        for idx in range(len(arr)):
            ot = int(arr.open_times[idx])
            all_open_times.add(ot)
            sym_rows[ot] = {
                "o": float(arr.opens[idx]),
                "h": float(arr.highs[idx]),
                "l": float(arr.lows[idx]),
                "c": float(arr.closes[idx]),
                "v": float(arr.volumes[idx]),
            }
        series_map[sym] = sym_rows

    if not all_open_times:
        return None

    sorted_times = sorted(all_open_times)
    num_bars = len(sorted_times)
    num_tickers = len(upper_tickers)

    opens = np.full((num_bars, num_tickers), np.nan, dtype=np.float64)
    highs = np.full((num_bars, num_tickers), np.nan, dtype=np.float64)
    lows = np.full((num_bars, num_tickers), np.nan, dtype=np.float64)
    closes = np.full((num_bars, num_tickers), np.nan, dtype=np.float64)
    volumes = np.full((num_bars, num_tickers), np.nan, dtype=np.float64)
    valid = np.zeros((num_bars, num_tickers), dtype=bool)

    for j, sym in enumerate(upper_tickers):
        rows = series_map[sym]
        if not rows:
            continue
        for i, ot in enumerate(sorted_times):
            rec = rows.get(ot)
            if rec is not None:
                opens[i, j] = rec["o"]
                highs[i, j] = rec["h"]
                lows[i, j] = rec["l"]
                closes[i, j] = rec["c"]
                volumes[i, j] = rec["v"]
                valid[i, j] = math.isfinite(rec["c"]) and rec["c"] > 0.0

    returns = np.zeros((num_bars, num_tickers), dtype=np.float64)
    if num_bars > 1:
        prev_c = closes[:-1, :]
        cur_c = closes[1:, :]
        ok = np.isfinite(prev_c) & np.isfinite(cur_c) & (prev_c > EPS)
        returns[1:, :] = np.where(ok, (cur_c - prev_c) / np.where(ok, prev_c, 1.0), 0.0)

    univ_upper = universe_name.strip().upper()
    global_data = {
        "dates": np.array(sorted_times, dtype=np.int64),
        "tickers": upper_tickers,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
        "return": returns,
        "ALL": valid,
        univ_upper: valid,
        "start_sim_di": num_bars - 1,
        "end_sim_di": num_bars - 1,
    }
    return global_data


def apply_long_only_and_cap(raw_vec: np.ndarray, max_weight: float = 1.0) -> np.ndarray:
    """
    Ép Spot Long-Only (kẹp < 0 và NaN về 0), chuẩn hóa tổng trọng số = 1.0,
    và áp dụng giới hạn `max_weight` (khớp 1:1 với BQSim/transformers/alpha_long_only.py).
    """
    out = np.zeros_like(raw_vec, dtype=np.float64)
    pos_indices: List[int] = []
    total = 0.0
    for idx, val in enumerate(raw_vec):
        v = float(val)
        if math.isfinite(v) and v > 0.0:
            out[idx] = v
            total += v
            pos_indices.append(idx)

    if total <= EPS or not pos_indices:
        return np.zeros_like(raw_vec, dtype=np.float64)

    weights = {idx: out[idx] / total for idx in pos_indices}
    cap = float(max_weight)
    if cap <= 0.0 or cap >= 1.0 - 1e-12:
        for idx, w in weights.items():
            out[idx] = w
        return out

    n_pos = len(pos_indices)
    if n_pos * cap >= 1.0 - 1e-9:
        fixed: Dict[int, float] = {}
        free = dict(weights)
        for _ in range(n_pos + 1):
            over = [idx for idx, w in free.items() if w > cap + 1e-12]
            if not over:
                break
            for idx in over:
                fixed[idx] = cap
                del free[idx]
            rem = max(1.0 - sum(fixed.values()), 0.0)
            free_sum = sum(free.values())
            if free_sum <= EPS or rem <= EPS:
                for idx in list(free.keys()):
                    free[idx] = 0.0
                break
            scale = rem / free_sum
            for idx in free:
                free[idx] *= scale
        for idx, w in fixed.items():
            out[idx] = w
        for idx, w in free.items():
            out[idx] = w
    else:
        # Không đủ số mã để giữ full 100% mà vẫn <= max_weight: giữ mỗi mã đúng cap (phần dư giữ USDT)
        for idx in pos_indices:
            out[idx] = cap

    return out


class PortfolioComboEngine:
    """
    Động cơ chạy Single Alpha & Bot Combo (Internal Netting) trên dữ liệu live:
    1. Chạy từng Alpha thành phần (import trực tiếp từ BQSim hoặc built-in).
    2. Chuẩn hóa L1 từng thành phần và cộng dồn theo trọng số Combo (Internal Netting -> tránh tự mua/bán chéo).
    3. Áp dụng Spot Long-Only + max_weight (hoặc chuẩn hóa L1 cho Futures Long/Short).
    4. Format trọng số 8 chữ số thập phân (ROUND_DOWN) bảo đảm sum(weight) <= 1.00000000.
    """

    def __init__(self, loader: BQSimModuleLoader) -> None:
        self.loader = loader

    def evaluate_strategy(
        self,
        spec: PortfolioStrategySpec,
        global_data: dict,
    ) -> List[dict]:
        tickers: List[str] = global_data["tickers"]
        num_bars = len(global_data["dates"])
        num_tickers = len(tickers)

        if num_bars < spec.min_bars_required or num_tickers == 0:
            return []

        di = num_bars - 1
        comp_weights = self._resolve_component_weights(spec.components)
        combined = np.zeros((num_tickers,), dtype=np.float64)
        has_any = False

        for comp, w in zip(spec.components, comp_weights):
            if abs(w) <= EPS:
                continue

            vec = self._run_component(comp, spec.universe, global_data, di)
            if vec is None:
                continue

            arr = np.nan_to_num(np.asarray(vec, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
            l1 = float(np.sum(np.abs(arr)))
            if l1 <= EPS:
                continue

            # Internal Netting: cộng có trọng số các alpha đã chuẩn hóa L1
            combined += w * (arr / l1)
            has_any = True

        if not has_any:
            return []

        if spec.mode == "SPOT_LONG_ONLY":
            final_weights = apply_long_only_and_cap(combined, max_weight=spec.max_weight)
        else:
            # FUTURES_LONG_SHORT: chuẩn hóa L1 sao cho sum(|w|) = 1.0 (giữ dấu âm cho Short)
            l1_total = float(np.sum(np.abs(combined)))
            final_weights = (
                combined / l1_total
                if l1_total > EPS
                else np.zeros((num_tickers,), dtype=np.float64)
            )

        closes_row = global_data["close"][di]
        allocations: List[dict] = []

        for idx, sym in enumerate(tickers):
            w_val = float(final_weights[idx])
            if abs(w_val) < 1e-6:
                continue
            ref_px = float(closes_row[idx])
            if not math.isfinite(ref_px) or ref_px <= 0.0:
                continue

            # Làm tròn xuống 8 chữ số bằng Decimal để không bao giờ vượt 1.00000000
            dec_w = Decimal(str(w_val)).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
            if dec_w == 0:
                continue

            allocations.append(
                {
                    "symbol": sym,
                    "weight": f"{dec_w:.8f}",
                    "refPrice": f"{ref_px:.8f}".rstrip("0").rstrip(".") if "." in f"{ref_px:.8f}" else str(ref_px),
                }
            )

        return allocations

    def _run_component(
        self,
        comp: StrategyComponentSpec,
        universe: str,
        global_data: dict,
        di: int,
    ) -> Optional[np.ndarray]:
        AlphaClass = self.loader.load_class(comp.processor, "Alpha")
        alp = AlphaClass()
        alp.id = comp.id
        alp.booksize = 1.0
        num_tickers = len(global_data["tickers"])
        alp.alpha = np.full((num_tickers,), np.nan, dtype=np.float64)
        alp.prev_alpha = np.zeros((num_tickers,), dtype=np.float64)

        xml_node = {"universe": universe, **{k: str(v) for k, v in comp.params.items()}}
        alp.create(global_data, xml_node)
        alp.generate(di)

        for t_cfg in comp.transforms:
            t_proc = str(t_cfg["processor"])
            TransformClass = self.loader.load_class(t_proc, "Transform")
            t_obj = TransformClass()
            t_node = {k: str(v) for k, v in t_cfg.items() if k != "processor"}
            t_obj.create(global_data, t_node)
            t_obj.transform(alp.alpha)

        return alp.alpha

    def _resolve_component_weights(
        self,
        components: Sequence[StrategyComponentSpec],
    ) -> List[float]:
        n = len(components)
        if n == 0:
            return []
        if any(c.weight is None for c in components):
            return [1.0 / n] * n
        total = sum(abs(float(c.weight or 0.0)) for c in components)
        if total <= EPS:
            return [1.0 / n] * n
        return [float(c.weight or 0.0) / total for c in components]
