# FinTrade Quant Worker (Độc lập — Single Alpha & Multi-Alpha Combo Runner)

Service Python **chạy hoàn toàn độc lập** với mã nguồn NestJS, hỗ trợ đồng thời cả:
1. **Single-Symbol Alpha Signal** (`trading.signals` — Pha 7, ví dụ `AlphaConfluenceStrategy`).
2. **Multi-Asset Portfolio & Combo Runner** (`trading.rebalance` — Nhánh 2, nạp trực tiếp các file Alpha & Transform từ repo `BQSim` qua `BQSIM_PATH`, chạy Internal Netting và gửi 1 danh mục mục tiêu duy nhất sang NestJS `PortfolioRebalancerService`).

---

## 1. Kiến trúc giao tiếp (Contract)

1. **Universe & Warm-up lịch sử (HTTP REST $\rightarrow$ NestJS)**:
   - Gọi `GET ${FINTRADE_API_URL}/api/market/universe?name=TOP30` lúc khởi động và tự refresh khi sang ngày UTC mới (`00:00 UTC`).
   - Gọi `GET ${FINTRADE_API_URL}/api/market/klines?symbol=<SYM>&interval=<IV>&limit=1000` để warm-up tối đa 1000 nến **đã chốt** (`isClosed = true`) vào `CandleBuffer`.
2. **Nến chốt thời gian thực (Apache Kafka `market.candles`)**:
   - Với **Single Alpha**: chạy ngay khi nhận nến chốt khớp `(symbol, interval)`.
   - Với **Portfolio / Combo**: đi qua `BarCloseBarrier` (gom theo `(strategyCode, interval, openTime)`), kích hoạt ngay khi đủ 100% mã trong Universe (`COMPLETE`) hoặc hết grace timeout `3.0s` (`TIMEOUT`), bảo đảm **at-most-once**.
3. **Internal Netting & Phát tín hiệu (RabbitMQ)**:
   - `PortfolioComboEngine` chạy từng alpha thành phần (nạp động từ `BQSIM_PATH` hoặc `builtin:momentum`), chuẩn hóa L1, cộng trọng số **Internal Netting** (triệt tiêu tín hiệu ngược chiều để tránh tự mua/bán chéo tốn phí), áp `SPOT_LONG_ONLY` + `max_weight` cap (hoặc giữ dấu âm ở `FUTURES_LONG_SHORT`), format `Decimal` 8 số thập phân (`ROUND_DOWN`).
   - Publish persistent + Publisher Confirms vào durable queue `trading.rebalance` (kèm DLX `rebalance.dlx` / DLQ `trading.rebalance.dlq`).

---

## 2. Cấu hình chiến lược (`strategies_config.json`)

Khai báo song song nhiều bot (Single Alpha hoặc Combo N Alpha) trực tiếp trong `quant-worker/strategies_config.json`:

```json
{
  "strategies": [
    {
      "strategyCode": "combo_spot_top30_1h",
      "enabled": true,
      "mode": "SPOT_LONG_ONLY",
      "universe": "TOP30",
      "interval": "1h",
      "maxWeight": 0.4,
      "barrierTimeoutSec": 3.0,
      "minBarsRequired": 30,
      "components": [
        { "id": "alpha_1", "processor": "alphas/alpha6/alpha6.py", "weight": 0.6, "params": { "days": "100", "mode": "13" } },
        { "id": "alpha_2", "processor": "builtin:momentum", "weight": 0.4, "params": { "lookback": 24 } }
      ]
    }
  ]
}
```

- Đặt `weight: null` (hoặc bỏ `weight`) ở các component để tự chia đều `1/N`.
- Đặt `BQSIM_PATH=D:/WORKSPACE/research/BQSim` trong `.env` để import trực tiếp mọi file Alpha/Transform của `BQSim` mà không cần copy-paste code.

---

## 3. Cài đặt & Chạy độc lập

```bash
cd quant-worker
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env
python main.py
```

> **Lưu ý cài TA-Lib trên Windows**: Nếu `pip install TA-Lib` yêu cầu biên dịch C, cài bản wheel dựng sẵn (hoặc dùng `conda install -c conda-forge ta-lib`) cho đúng phiên bản Python của bạn.

---

## 4. Chạy Unit Tests (không cần Broker)

```bash
python -m unittest discover -s tests -v
```
