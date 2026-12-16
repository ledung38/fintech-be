# 📋 Báo Cáo Bàn Giao & Trạng Thái Dự Án (Project Handover)
## FinTrade Backend: High-Throughput Algorithmic Trading & Paper-Trading Engine

> **Ngày cập nhật**: 04/12/2026  
> **Trạng thái tổng thể**: Đã hoàn thành **Pha 1 → Pha 7 + Nhánh 2 (Multi-Asset & Multi-Alpha / Combo Portfolio Engine nối thẳng `BQSim`, dự phòng schema Futures)** cùng toàn bộ tài liệu kỹ thuật (**26 ADRs**). Biên dịch sạch (`nest build: 0 error`), **113/113 Jest tests PASS** (18 suites) + **12/12 Python `quant-worker` unit tests PASS**. Sẵn sàng chạy migration, kiểm thử live End-to-End hoặc chuyển sang **Pha 8 (Containerize, K3s & Metrics)**.

---

## 1. Trạng Thái Hiện Tại (Current Status)

| Thành phần | Trạng thái | Chi tiết |
| :--- | :--- | :--- |
| **Hạ tầng Docker** | ✅ Cấu hình xong | Postgres 15, Redis 7, RabbitMQ 3.13, Kafka 3.7 (KRaft), Centrifugo v5 |
| **Pha 1: Core Setup** | ✅ Hoàn tất | Config environment type-safe (kèm `BINANCE_KLINE_INTERVALS`, `KLINE_WARMUP_BARS=1000`, `REBALANCE_QUEUE`), Centrifugo config |
| **Pha 2: Sổ Cái Kép (Multi-Asset Ledger)** | ✅ Nâng cấp Nhánh 2 | `account.currency` & `order.locked_currency` mở sang `varchar(20)`, tự mở ví `0.00000000` an toàn (`INSERT ... ON CONFLICT DO NOTHING` + `SELECT FOR UPDATE`), Double-Entry Ledger & Self-Audit |
| **Pha 3: Dynamic Market Data Hub** | ✅ Nâng cấp Nhánh 2 | `UniverseService` (`/exchangeInfo` + cron `00:00:05 UTC` tính 20d `quoteVolume` cho `ALL, TOP10..TOP100`, loại Stablecoin/Fiat), `!miniTicker@arr` (giá live toàn sàn) + Monotonic Timestamp Guard, Demand-Driven `@kline` (gồm `4h`), kho nến 3 tầng (`market_candle` + RAM 1000 bar + Kafka) |
| **Pha 4: Order & RabbitMQ** | ✅ Nâng cấp Nhánh 2 | Entity `Order` (dự phòng cột Futures), Redis + DB Idempotency 2 tầng, RabbitMQ (`orders.queue`, `trading.signals`, `trading.rebalance` + đầy đủ DLQ) |
| **Pha 5: Matching Engine** | ✅ Nâng cấp Nhánh 2 | Lazy-init In-Memory Orderbook (`getOrCreateOrderBook`) cho mọi cặp Spot USDT động, Price-Time Priority, khớp lệnh lai + `onPriceUpdate()` |
| **Pha 6: Centrifugo Gateway** | ✅ Hoàn tất | Dedicated WebSocket Gateway, HMAC-SHA256 JWT auth, Leading + Trailing Edge 100ms Depth Throttling |
| **Pha 7 + Nhánh 2: Multi-Alpha & Combo Portfolio Engine** | ✅ Hoàn tất | `GridTradingWorker` (`GRID_TRADING`), `SignalConsumerService` (`ALPHA_SIGNAL`), **`PortfolioRebalancerService` (`PORTFOLIO_REBALANCE`, Sell-First $\rightarrow$ Buy-After, `bot_position` cô lập từng bot, API `GET /api/bots/:id/positions`)**, và **`quant-worker/` Python (`BarCloseBarrier` + `BQSimModuleLoader` + `PortfolioComboEngine` Internal Netting)** |
| **Pha 8: K3s Deployment** | ⏳ **Sẵn sàng triển khai** | Dockerfile multi-stage, K3s manifests, Prometheus & Grafana Metrics, tối ưu RAM $\le$ 8GB |

---

## 2. Chi Tiết Nâng Cấp Nhánh 2 (Multi-Asset & Combo Portfolio Engine)

### 2.1. Bước 2.1 — Multi-Asset Ledger & Futures-Ready Schema
- [x] Migration `1760000000000-multi-asset-and-bot-position.ts`: chuyển `account.currency` và `order.locked_currency` $\rightarrow$ `varchar(20)`, thêm `PORTFOLIO_REBALANCE` vào `bot_config_bot_type_enum`, thêm cột dự phòng Futures (`market_mode`, `position_side`, `leverage`, `reduce_only`), tạo bảng `bot_position` và `universe_snapshot`.
- [x] Entities mới: `BotPosition` (`src/entities/bot-position.entity.ts`), `UniverseSnapshot` (`src/entities/universe-snapshot.entity.ts`).
- [x] `AccountService`: `normalizeCurrency()` + `getOrCreateAccount()` dùng `orIgnore()` chống race condition khi auto-provision altcoin mới.

### 2.2. Bước 2.2 — Dynamic Market Hub (`UniverseService` + `!miniTicker@arr`)
- [x] `UniverseService` (`src/api/market/universe.service.ts`): đồng bộ `/exchangeInfo`, chốt `ALL, TOP10, TOP20, TOP30, TOP50, TOP100` lúc `00:00:05 UTC` khớp 1:1 công thức `BQSim` (20d `quoteVolume > 1M USDT/ngày`, loại Stablecoin/Fiat). Mở `GET /api/market/universe` & `GET /api/market/universes`.
- [x] `BinanceIngestionService` & `CandleAggregatorService`: thêm `!miniTicker@arr` + Monotonic Timestamp Guard (`updateReferencePrice()`), Demand-Driven `syncDemandKlineTargets()`, hỗ trợ thêm khung `'4h'`.
- [x] `OrderService` & `MatchingService`: mở khóa đa symbol động + lazy-init Orderbook (`getOrCreateOrderBook`).

### 2.3. Bước 2.3 — `PortfolioRebalancerService` (NestJS)
- [x] `OrderRabbitmqService`: thêm durable queue `trading.rebalance` (+ `rebalance.dlx` / `trading.rebalance.dlq`), `prefetch = 1`, Manual Ack.
- [x] `PortfolioRebalancerService` (`src/api/bot/portfolio-rebalancer.service.ts`): Sell-First $\rightarrow$ Buy-After bằng `BigNumber.js`, bán sạch coin rớt khỏi rổ (`isFullExit`), thoát 100% cash khi `allocations: []`, Min Notional (`10 USDT`), Turnover Deadband (`2%`), Staleness Guard, Idempotency-Key $\le 64$ ký tự, cô lập vị thế theo `bot_position`, tự đồng bộ Demand-Driven `@kline` khi `start/stop`.
- [x] API mới: `GET /api/bots/:id/positions` (mark-to-market Unrealized PnL) + thống kê `rebalance` trong `GET /api/bots/signals/status`.

### 2.4. Bước 2.4 — `quant-worker/` Multi-Strategy & Combo Runner nối thẳng `BQSim`
- [x] `quant-worker/strategies_config.json`: khai báo song song N bot Single Alpha hoặc Combo đa tỷ trọng, mọi Universe & Interval, hỗ trợ `SPOT_LONG_ONLY` & `FUTURES_LONG_SHORT`.
- [x] `quant-worker/bar_close_barrier.py`: `BarCloseBarrier` gom nến đóng theo `(strategy, interval, openTime)`, kích hoạt `COMPLETE` (100% symbol) hoặc `TIMEOUT` (`3s`), bảo đảm at-most-once.
- [x] `quant-worker/bqsim_adapter.py`: `build_panel_global_data()`, `BQSimModuleLoader` (import trực tiếp file Alpha & Transform từ `BQSIM_PATH`), `PortfolioComboEngine` (Internal Netting + `LongOnly` + `max_weight` cap + `Decimal ROUND_DOWN`).
- [x] `quant-worker/signal_contract.py`, `signal_publisher.py`, `main.py`: nối trọn vẹn `GET /api/market/universe` $\rightarrow$ Kafka `market.candles` $\rightarrow$ RabbitMQ `trading.rebalance`.
- [x] Tài liệu ADR: Bổ sung **ADR 25** và **ADR 26** vào `docs/ENGINEERING_LOG.md` & `ENGINEERING_LOG.md`.

---

## 3. Lệnh Chạy & Kiểm Thử

```bash
# 1. Khởi động hạ tầng Docker (Postgres, Redis, RabbitMQ, Kafka, Centrifugo)
docker-compose -f docker-compose-dev.yml up -d

# 2. Build & chạy toàn bộ migrations (gồm 1760000000000-multi-asset-and-bot-position.ts)
npm.cmd run build
npm.cmd run migration

# 3. Chạy toàn bộ Unit Tests NestJS (113/113 PASS - 18 test suites)
npm.cmd run test

# 4. Chạy toàn bộ Unit Tests Python quant-worker (12/12 PASS)
python -m unittest discover -s quant-worker/tests -v

# 5. Chạy NestJS dev server
npm.cmd run start:dev
# Swagger UI: http://localhost:8000/api-docs
# Universe API: GET http://localhost:8000/api/market/universe?name=TOP30
# Bot Positions API: GET http://localhost:8000/api/bots/:id/positions

# 6. Chạy Python quant-worker độc lập (terminal riêng)
cd quant-worker
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # Trỏ BQSIM_PATH tới repo BQSim của bạn
python main.py
```

---

## 4. Bước Tiếp Theo: **Pha 8 - Containerize, Kubernetes (K3s) & Metrics**
1. Multi-stage `Dockerfile` cho cả NestJS và `quant-worker`.
2. K3s manifests (`Deployment`, `Service`, `ConfigMap`, `Secret`, `HPA`) tối ưu $\le 8\text{GB RAM}$.
3. Health checks (`/health/liveness`, `/health/readiness`) & Graceful Shutdown.
4. Prometheus & Grafana Metrics (TPS, Matching Latency, Kline/Rebalance E2E Latency, RabbitMQ queue depth).
