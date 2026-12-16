from decimal import Decimal
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from bar_close_barrier import BarCloseBarrier
from bqsim_adapter import (
    BQSimModuleLoader,
    PortfolioComboEngine,
    PortfolioStrategySpec,
    StrategyComponentSpec,
    apply_long_only_and_cap,
    build_panel_global_data,
    load_portfolio_strategies,
)
from candle_buffer import CandleBuffer
from signal_contract import build_rebalance_payload


def _make_candle(symbol: str, interval: str, open_time: int, close: float) -> dict:
    return {
        "symbol": symbol,
        "interval": interval,
        "openTime": open_time,
        "closeTime": open_time + 3_600_000 - 1,
        "open": f"{close * 0.99:.4f}",
        "high": f"{close * 1.01:.4f}",
        "low": f"{close * 0.98:.4f}",
        "close": f"{close:.4f}",
        "volume": "1000.0000",
        "tradesCount": 50,
        "isClosed": True,
    }


class TestBarCloseBarrier(unittest.TestCase):
    def test_triggers_immediately_when_all_universe_symbols_arrive_and_blocks_retrigger(self):
        barrier = BarCloseBarrier()
        expected = {"BTCUSDT", "ETHUSDT", "ZECUSDT"}

        self.assertIsNone(
            barrier.record_arrival("combo_v1", "1h", 1000, 1999, "BTCUSDT", expected, 3.0, now_monotonic=10.0)
        )
        self.assertIsNone(
            barrier.record_arrival("combo_v1", "1h", 1000, 1999, "ETHUSDT", expected, 3.0, now_monotonic=10.2)
        )
        trigger = barrier.record_arrival("combo_v1", "1h", 1000, 1999, "ZECUSDT", expected, 3.0, now_monotonic=10.4)
        self.assertIsNotNone(trigger)
        self.assertEqual(trigger.reason, "COMPLETE")
        self.assertEqual(trigger.arrived_symbols, expected)
        self.assertEqual(barrier.pending_count(), 0)

        # At-most-once: late/duplicate arrival MUST NOT re-trigger
        dup = barrier.record_arrival("combo_v1", "1h", 1000, 1999, "BTCUSDT", expected, 3.0, now_monotonic=11.0)
        self.assertIsNone(dup)

    def test_triggers_on_grace_timeout_with_partial_symbols(self):
        barrier = BarCloseBarrier()
        expected = {"BTCUSDT", "ETHUSDT", "ZECUSDT"}

        barrier.record_arrival("combo_v1", "1h", 2000, 2999, "BTCUSDT", expected, 3.0, now_monotonic=100.0)
        barrier.record_arrival("combo_v1", "1h", 2000, 2999, "ETHUSDT", expected, 3.0, now_monotonic=100.5)

        # Before 3.0s grace timeout -> nothing fires
        self.assertEqual(barrier.collect_timed_out(now_monotonic=102.9), [])

        # At 3.1s -> fires TIMEOUT with the 2 arrived symbols
        fired = barrier.collect_timed_out(now_monotonic=103.1)
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0].reason, "TIMEOUT")
        self.assertEqual(fired[0].arrived_symbols, {"BTCUSDT", "ETHUSDT"})
        self.assertEqual(fired[0].expected_count, 3)

        # Late ZECUSDT arriving at 104.0s is ignored cleanly
        late = barrier.record_arrival("combo_v1", "1h", 2000, 2999, "ZECUSDT", expected, 3.0, now_monotonic=104.0)
        self.assertIsNone(late)


class TestPortfolioComboEngineAndAdapter(unittest.TestCase):
    def _write_temp_alpha(self, tmpdir: str, filename: str, vector_literal: str) -> str:
        path = os.path.join(tmpdir, filename)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(
                "class Alpha:\n"
                "    def create(self, global_data, xml_node):\n"
                "        self.vec = " + vector_literal + "\n"
                "    def generate(self, di):\n"
                "        for i, v in enumerate(self.vec):\n"
                "            self.alpha[i] = v\n"
            )
        return path

    def _build_buffer(self, symbols, n_bars=40):
        buf = CandleBuffer(max_size=1000)
        base_prices = {"BTCUSDT": 90000.0, "SOLUSDT": 200.0, "ZECUSDT": 50.0, "AVAXUSDT": 30.0}
        for sym in symbols:
            candles = [
                _make_candle(sym, "1h", 1700000000000 + i * 3_600_000, base_prices.get(sym, 100.0) * (1.0 + 0.001 * i))
                for i in range(n_bars)
            ]
            buf.load_initial(sym, "1h", candles)
        return buf

    def test_internal_netting_cancels_opposing_signals_and_enforces_long_only_cap(self):
        symbols = ["BTCUSDT", "SOLUSDT", "ZECUSDT"]
        buf = self._build_buffer(symbols, n_bars=35)
        gdata = build_panel_global_data(buf, symbols, "1h", "TOP30")
        self.assertIsNotNone(gdata)
        self.assertEqual(gdata["close"].shape, (35, 3))

        with tempfile.TemporaryDirectory() as tmpdir:
            # Alpha A: +1 BTC, +1 SOL, 0 ZEC  -> L1 = 2 -> (+0.5, +0.5, 0)
            # Alpha B: -1 BTC, 0 SOL, +1 ZEC  -> L1 = 2 -> (-0.5, 0, +0.5)
            # Equal 50/50 combo netting: BTC = 0.0 (triệt tiêu hoàn toàn!), SOL = +0.25, ZEC = +0.25
            a_path = self._write_temp_alpha(tmpdir, "alpha_a.py", "[1.0, 1.0, 0.0]")
            b_path = self._write_temp_alpha(tmpdir, "alpha_b.py", "[-1.0, 0.0, 1.0]")

            spec = PortfolioStrategySpec(
                strategy_code="combo_netting_test",
                enabled=True,
                mode="SPOT_LONG_ONLY",
                universe="TOP30",
                interval="1h",
                max_weight=1.0,
                min_bars_required=10,
                components=[
                    StrategyComponentSpec(id="a", processor=a_path, weight=0.5),
                    StrategyComponentSpec(id="b", processor=b_path, weight=0.5),
                ],
            )

            engine = PortfolioComboEngine(loader=BQSimModuleLoader(tmpdir))
            allocs = engine.evaluate_strategy(spec, gdata)

            alloc_map = {a["symbol"]: Decimal(a["weight"]) for a in allocs}
            self.assertNotIn("BTCUSDT", alloc_map)  # Opposing signals cancelled via Internal Netting!
            self.assertEqual(alloc_map["SOLUSDT"], Decimal("0.50000000"))
            self.assertEqual(alloc_map["ZECUSDT"], Decimal("0.50000000"))
            self.assertLessEqual(sum(alloc_map.values()), Decimal("1.00000000"))

    def test_spot_returns_empty_allocations_when_all_signals_negative_or_zero(self):
        symbols = ["BTCUSDT", "SOLUSDT"]
        buf = self._build_buffer(symbols, n_bars=20)
        gdata = build_panel_global_data(buf, symbols, "1h", "TOP30")

        with tempfile.TemporaryDirectory() as tmpdir:
            neg_path = self._write_temp_alpha(tmpdir, "alpha_neg.py", "[-1.0, -0.5]")
            spec = PortfolioStrategySpec(
                strategy_code="spot_cash_exit",
                enabled=True,
                mode="SPOT_LONG_ONLY",
                universe="TOP30",
                interval="1h",
                min_bars_required=10,
                components=[StrategyComponentSpec(id="neg", processor=neg_path, weight=1.0)],
            )
            engine = PortfolioComboEngine(loader=BQSimModuleLoader(tmpdir))
            allocs = engine.evaluate_strategy(spec, gdata)
            self.assertEqual(allocs, [])  # 100% USDT cash!

    def test_max_weight_cap_redistributes_excess_and_never_exceeds_one(self):
        # Raw weights: [0.80, 0.10, 0.10] with max_weight=0.40 -> [0.40, 0.30, 0.30]
        capped = apply_long_only_and_cap(np.array([0.80, 0.10, 0.10]), max_weight=0.40)
        self.assertAlmostEqual(capped[0], 0.40, places=6)
        self.assertAlmostEqual(capped[1], 0.30, places=6)
        self.assertAlmostEqual(capped[2], 0.30, places=6)
        self.assertAlmostEqual(float(np.sum(capped)), 1.0, places=6)

        # Only 2 positive assets with max_weight=0.40 -> [0.40, 0.40] (20% kept in USDT cash)
        capped_two = apply_long_only_and_cap(np.array([0.90, 0.10, -0.50]), max_weight=0.40)
        self.assertAlmostEqual(capped_two[0], 0.40, places=6)
        self.assertAlmostEqual(capped_two[1], 0.40, places=6)
        self.assertEqual(capped_two[2], 0.0)

    def test_futures_mode_preserves_negative_short_weights(self):
        symbols = ["BTCUSDT", "SOLUSDT"]
        buf = self._build_buffer(symbols, n_bars=20)
        gdata = build_panel_global_data(buf, symbols, "1h", "TOP30")

        with tempfile.TemporaryDirectory() as tmpdir:
            ls_path = self._write_temp_alpha(tmpdir, "alpha_ls.py", "[1.0, -1.0]")
            spec = PortfolioStrategySpec(
                strategy_code="futures_ls",
                enabled=True,
                mode="FUTURES_LONG_SHORT",
                universe="TOP30",
                interval="1h",
                min_bars_required=10,
                components=[StrategyComponentSpec(id="ls", processor=ls_path, weight=1.0)],
            )
            engine = PortfolioComboEngine(loader=BQSimModuleLoader(tmpdir))
            allocs = engine.evaluate_strategy(spec, gdata)
            alloc_map = {a["symbol"]: Decimal(a["weight"]) for a in allocs}
            self.assertEqual(alloc_map["BTCUSDT"], Decimal("0.50000000"))
            self.assertEqual(alloc_map["SOLUSDT"], Decimal("-0.50000000"))

    def test_loads_strategies_config_json_and_builds_rebalance_contract(self):
        cfg_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "strategies_config.json")
        )
        specs = load_portfolio_strategies(cfg_path)
        self.assertGreaterEqual(len(specs), 1)
        self.assertEqual(specs[0].strategy_code, "combo_spot_top30_1h")

        # Run built-in momentum combo on synthetic data
        symbols = ["BTCUSDT", "SOLUSDT", "ZECUSDT"]
        buf = self._build_buffer(symbols, n_bars=35)
        gdata = build_panel_global_data(buf, symbols, "1h", "TOP30")
        engine = PortfolioComboEngine(loader=BQSimModuleLoader(""))
        allocs = engine.evaluate_strategy(specs[0], gdata)
        self.assertGreater(len(allocs), 0)

        payload = build_rebalance_payload(
            strategy_code=specs[0].strategy_code,
            mode=specs[0].mode,
            universe=specs[0].universe,
            interval=specs[0].interval,
            candle_open_time=1767657600000,
            candle_close_time=1767661199999,
            allocations=allocs,
            generated_at_ms=1767661201500,
        )
        self.assertEqual(payload["rebalanceId"], "combo_spot_top30_1h:TOP30:1h:1767657600000")
        self.assertEqual(payload["mode"], "SPOT_LONG_ONLY")
        self.assertEqual(payload["universe"], "TOP30")
        self.assertEqual(payload["interval"], "1h")

    def test_real_bqsim_transformer_loads_cleanly_when_repo_present(self):
        bqsim_repo = r"D:\WORKSPACE\research\BQSim"
        if not os.path.exists(os.path.join(bqsim_repo, "transformers", "alpha_long_only.py")):
            self.skipTest("BQSim repo not found on host")

        loader = BQSimModuleLoader(bqsim_repo)
        TransformClass = loader.load_class("transformers/alpha_long_only.py", "Transform")
        t = TransformClass()
        t.create({}, {"max_weight": "0.40"})
        vec = np.array([10.0, -5.0, 2.0, 2.0], dtype=np.float64)
        t.transform(vec)
        self.assertEqual(vec[1], 0.0)
        self.assertAlmostEqual(vec[0], 0.40, places=6)
        self.assertAlmostEqual(float(np.sum(vec)), 1.0, places=6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
