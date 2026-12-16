# FinTrade Engine Backend (`fintrade-be`)
## High-Throughput Algorithmic Trading, Paper/Live Execution & Double-Entry Ledger Engine

Nền tảng backend sàn giao dịch mô phỏng (Paper-Trading), kết nối thực thi tiền thật/Testnet trên Binance (`BINANCE_TESTNET` / `BINANCE_LIVE`), chạy Bot thuật toán đa chiến lược (Grid, Single Alpha, Multi-Alpha Portfolio Combo nối trực tiếp `BQSim`), Sổ cái kép (Double-Entry Ledger) chuẩn `BigNumber.js`, và giám sát hiệu suất thời gian thực qua Centrifugo v5.

---

## 1. Kiến trúc tổng thể (5 Planes tách biệt)

```text
Binance WS (@trade, @kline, @depth20, !miniTicker@arr)
        │
        ▼
[1. Data Plane]  BinanceIngestionService ──► Kafka (market.ticks, market.candles)
                 CandleStore (RAM 1000 bars) + PostgreSQL (market_candle) + UniverseService (TOP10..100)
        │
        ▼
[2. Quant Plane] quant-worker (Python độc lập, nối BQSim qua BQSIM_PATH)
                 BarCloseBarrier + PortfolioComboEngine (Internal Netting)
        │  RabbitMQ: trading.signals / trading.rebalance (Manual Ack + DLQ)
        ▼
[3. Transaction & Execution Plane]
   ├── PAPER Mode: OrderService (Idempotency 2 tầng + SELECT FOR UPDATE)
   │               ──► RabbitMQ orders.queue ──► MatchingService (In-Memory OrderBook + Hybrid Sim)
   │               ──► AccountService (Double-Entry Ledger numeric(28,8))
   └── LIVE / TESTNET Mode (Cách ly 100% khỏi Paper & Internal OrderBook):
                   OrderService ──► BinanceLiveExecutionAdapter (AES-256-GCM + HMAC-SHA256
                   + newClientOrderId + Max Notional Guard + Kill Switch + Timeout Recovery)
        │
        ▼
[4. Analytics & Audit Plane (CQRS Hybrid)]
   ├── Write Model (Source of Truth): order.bot_id & trade.bot_id ──► GET /api/bots/:id/audit
   └── Read Model (Time-Series): bot_equity_snapshot & portfolio_equity_snapshot (START/REBALANCE/STOP + 5m Cron)
        │
        ▼
[5. Realtime Gateway Plane]
   RabbitMQ fintrade.events (#) ──► RealtimeConsumerService ──► Centrifugo v5 (Go)
   - Public:  public:ticks:*, public:candles:*:*, public:orderbook:*, public:trades:*
   - Private: personal:<userId> (ORDER_UPDATE, TRADE_EXECUTED, BOT_STATUS, BOT_POSITION_UPDATE, BOT_EQUITY_POINT, BOT_EXECUTION)
```

---

## 2. Tech Stack & Hạ tầng Local

- **Backend**: NestJS v10 (Express), Node.js `>= 20.x`, TypeScript Strict, `bignumber.js`, `typeorm` v0.3, `ws`, `kafkajs`, `amqplib`, `winston`, `@nestjs/swagger`.
- **Quant Worker**: Python 3.10+ (`quant-worker/`), `TA-Lib`, `kafka-python`, `pika`, tích hợp trực tiếp `BQSim`.
- **Docker Stack (`docker-compose-dev.yml`)**:
  - **PostgreSQL 15** (`localhost:5432`) — Ledger, Orders, Trades, Candles, Universes, Bot Positions, Encrypted Credentials, Equity Snapshots.
  - **Redis 7** (`localhost:6379`) — Distributed Idempotency Lock & Caching.
  - **RabbitMQ 3.13** (`localhost:5672`, UI `http://localhost:15672`) — Transaction Plane (`orders.queue`, `trading.signals`, `trading.rebalance`, DLQs, `fintrade.events`).
  - **Apache Kafka 3.7 KRaft** (`localhost:9092`, JVM Heap `<= 512MB`) — Market Data Streaming (`market.ticks`, `market.candles`).
  - **Centrifugo v5** (`http://localhost:8001`, WS `ws://localhost:8001/connection/websocket`) — Dedicated Go WebSocket Server (`~30MB RAM`).

---

## 3. Khởi chạy nhanh (Quick Start)

> Trên Windows PowerShell nếu bị chặn script `npm.ps1`, dùng `npm.cmd`.

```bash
# 1. Cài đặt dependencies & cấu hình biến môi trường
npm.cmd install
copy .env.example .env
# Lưu ý: Đặt CREDENTIAL_ENCRYPTION_KEY (>= 32 ký tự) và JWT_SECRET trong .env

# 2. Khởi động 5 container hạ tầng
docker-compose -f docker-compose-dev.yml up -d

# 3. Chạy toàn bộ 9 Database Migrations & Seed tài khoản Super Admin
npm.cmd run migration
npm.cmd run seed
# Default Admin: admin / Admin@123

# 4. Chạy NestJS Backend (Dev watch mode)
npm.cmd run start:dev
```

- **API Base URL**: `http://localhost:8000/api`
- **Swagger UI**: `http://localhost:8000/api-docs`
- **Health Check**: `http://localhost:8000/api/health`
- **Frontend Terminal (`fintrade-fe`)**: `http://localhost:3038`

### Chạy Python Quant Worker (tùy chọn khi chạy Bot Alpha / Portfolio Combo)
Xem chi tiết tại [`quant-worker/README.md`](./quant-worker/README.md):
```bash
cd quant-worker
copy .env.example .env
python main.py
```

---

## 4. Cấu trúc Module & Migrations

```text
fintrade-be/
├── src/api/
│   ├── account/        # Multi-Asset Wallet, Faucet, Double-Entry Ledger, Self-Audit
│   ├── market/         # Binance WS/REST, Kafka Producer, CandleStore, Backfill, UniverseService
│   ├── order/          # Idempotency 2 tầng, RabbitMQ Order Queue, Cancel/Live Routing
│   ├── matching/       # In-Memory OrderBook, Dual-Mode Merger (Binance + Internal), Trade Settlement
│   ├── bot/            # Grid, Alpha Signal, Portfolio Rebalancer, BotAnalytics & Bot Self-Audit
│   ├── execution/      # AES-256-GCM Credentials, Binance Live/Testnet Adapter, Kill Switch, Live Wallet
│   ├── realtime/       # Centrifugo v5 Gateway, JWT Tokens, OrderbookThrottler, Event Bridge
│   ├── admin/          # Auth JWT & Admin Management
│   ├── role/           # RBAC Roles & Permissions
│   └── upload/         # Media Upload
├── quant-worker/       # Python Quant Worker (Single Alpha & BQSim Portfolio Combo Runner)
├── src/migrations/     # 9 migrations theo thứ tự thời gian (1700000000000 -> 1780000000000)
└── docs/
    ├── ENGINEERING_LOG.md      # 27 Architecture Decision Records (ADR 1 -> ADR 27)
    ├── MARKET_DATA_FLOWS.md    # Bản đồ luồng dữ liệu (@trade, !miniTicker@arr, @kline, @depth20)
    ├── RUN_AND_TEST_GUIDE.md   # Hướng dẫn chạy & kiểm thử từng phân hệ
    └── NESTJS_TYPEORM_GUIDE.md # Cẩm nang NestJS, TypeORM, Decorators & DI
```

### Danh sách 9 Database Migrations
1. `1700000000000-init-base-tables.ts` — `admin`, `role`, `permission`, `upload`
2. `1710000000000-create-ledger-tables.ts` — `account`, `ledger_entry` (`numeric(28, 8)`)
3. `1720000000000-create-order-table.ts` — `order` (unique `idempotency_key`)
4. `1730000000000-create-trade-table.ts` — `trade`
5. `1740000000000-create-bot-config-table.ts` — `bot_config`
6. `1750000000000-create-market-candle-and-alpha-bot.ts` — `market_candle` + `ALPHA_SIGNAL`
7. `1760000000000-multi-asset-and-bot-position.ts` — Multi-Asset `varchar(20)`, `bot_position`, `universe_snapshot`, cột dự phòng Futures
8. `1770000000000-add-live-execution-and-credentials.ts` — `exchange_credential` (AES-256-GCM) + cột `execution_mode` / `exchange_order_id`
9. `1780000000000-add-bot-audit-and-equity-snapshots.ts` — `order.bot_id`, `trade.bot_id`, `bot_equity_snapshot`, `portfolio_equity_snapshot`

---

## 5. Kiểm thử & Chất lượng mã nguồn

```bash
# NestJS Unit Tests (22 suites, 140 tests — không cần Docker/DB)
npm.cmd run test -- --runInBand

# Production Build
npm.cmd run build

# Python Quant Worker Unit Tests (12 tests)
cd quant-worker && python -m unittest discover -s tests -v

# Linter & Formatter
npm.cmd run lint
npm.cmd run format
```
