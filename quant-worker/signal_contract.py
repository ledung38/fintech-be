def build_signal_payload(
    strategy_code: str,
    candle: dict,
    action: int,
    generated_at_ms: int,
) -> dict:
    """
    Hợp đồng JSON đẩy sang RabbitMQ queue `trading.signals`.
    signalId xác định trước theo (strategyCode, symbol, interval, candleOpenTime)
    để NestJS dùng làm Idempotency-Key chống đặt lệnh trùng tuyệt đối.
    """
    symbol = str(candle["symbol"]).upper()
    interval = str(candle["interval"])
    open_time = int(candle["openTime"])
    close_time = int(candle["closeTime"])

    return {
        "signalId": f"{strategy_code}:{symbol}:{interval}:{open_time}",
        "strategyCode": strategy_code,
        "symbol": symbol,
        "interval": interval,
        "candleOpenTime": open_time,
        "candleCloseTime": close_time,
        "action": action,
        "refPrice": str(candle["close"]),
        "generatedAt": generated_at_ms,
    }


def build_rebalance_payload(
    strategy_code: str,
    mode: str,
    universe: str,
    interval: str,
    candle_open_time: int,
    candle_close_time: int,
    allocations: list,
    generated_at_ms: int,
) -> dict:
    """
    Hợp đồng JSON đẩy sang RabbitMQ queue `trading.rebalance` (khớp 1:1 với TargetPortfolioPayload của NestJS).
    - allocations = [] -> thoát 100% về USDT cash.
    - Mỗi phần tử trong allocations có dạng {"symbol": "BTCUSDT", "weight": "0.35000000", "refPrice": "94200.00"}.
    """
    univ_upper = universe.strip().upper()
    return {
        "rebalanceId": f"{strategy_code}:{univ_upper}:{interval}:{int(candle_open_time)}",
        "strategyCode": strategy_code,
        "mode": mode,
        "universe": univ_upper,
        "interval": interval,
        "candleOpenTime": int(candle_open_time),
        "candleCloseTime": int(candle_close_time),
        "allocations": allocations,
        "generatedAt": int(generated_at_ms),
    }
