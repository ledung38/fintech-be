# Hướng dẫn dự án: FinTrade Backend
## High-Throughput Algorithmic Trading, Paper/Live Execution & Portfolio Engine

> **Mục tiêu dự án**: Xây dựng nền tảng sàn giao dịch mô phỏng (Paper-Trading), kết nối thực thi Binance Testnet/Live tiền thật an toàn, và chạy bot thuật toán thời gian thực trên dữ liệu thật của Binance (~400 cặp Spot USDT, đa khung `1s/1m/5m/15m/1h/4h/1d`). Dự án phục vụ mục tiêu học tập chuyên sâu và chuẩn bị phỏng vấn Senior/Lead Backend & System Design (*Tính toàn vẹn dữ liệu tài chính, Event-Driven Architecture, High-Throughput Streaming, Concurrency Control, Live Execution Safety và CQRS Analytics*).

---

## 1. Công nghệ & Thư viện chính (Tech Stack)

- **Framework & Runtime**:
  - **NestJS v10** (nền tảng Express), Node.js (`>= 20.x`), TypeScript Strict Mode.
- **Database, Caching & Ledger**:
  - **PostgreSQL 15**: Lưu trữ giao dịch, tài khoản đa tài sản (`varchar(20)`), Sổ cái kép (Double-Entry Ledger), nến lịch sử (`market_candle`), `universe_snapshot`, `bot_position`, `exchange_credential` (mã hóa AES-256-GCM), và time-series `bot_equity_snapshot` / `portfolio_equity_snapshot`.
  - **TypeORM v0.3**: Data Mapper pattern, quản lý Transaction, Row-Level Locking (`SELECT FOR UPDATE`), 9 Migrations có versioning.
  - **Redis 7**: Cache, Distributed Lock (Idempotency Key TTL 120s) & Rate Limiting.
- **Message Brokers & Streaming**:
  - **Apache Kafka 3.7 (KRaft Mode)**: Data Plane - Xử lý luồng dữ liệu thị trường trực tiếp tốc độ cao (`market.ticks`, `market.candles`). Chạy không cần ZooKeeper, JVM Heap giới hạn `<= 512MB`.
  - **RabbitMQ 3.13 (Alpine)**: Transaction & Event Plane - Hàng đợi lệnh & tín hiệu (`orders.queue`, `trading.signals`, `trading.rebalance`, DLQs, manual ack, publisher confirms) và Topic Exchange `fintrade.events`.
- **Realtime Gateway**:
  - **Centrifugo v5**: Dedicated WebSocket Server bằng Go (`~30MB RAM`), phát public market feeds (`public:*`) và private user/bot feeds (`personal:<userId>`).
- **Quant Plane độc lập (`quant-worker/`)**:
  - Python 3.10+ kết hợp `TA-Lib`, `BarCloseBarrier`, `PortfolioComboEngine` (Internal Netting) nối trực tiếp repo `BQSim` qua `BQSIM_PATH`.
- **Thư viện Chuyên dụng Tài chính & Hạ tầng**:
  - **`bignumber.js`**: Tính toán toàn bộ số dư, giá, khối lượng, PnL, ROI%, Max Drawdown (loại trừ 100% lỗi sai số dấu phẩy động IEEE 754).
  - **`ws`**: WebSocket Client hiệu năng cao kết nối Binance Public Stream (`@trade`, `@kline`, `@depth20@1000ms`, `!miniTicker@arr`).
  - **`class-validator` & `class-transformer`**, **`@nestjs/swagger`**, **`winston`**, **`jest` & `ts-jest`**.

---

## 2. Cấu trúc thư mục (Architecture & Directory Structure)

```text
fintrade-be/
├── docs/                        # Tài liệu kỹ thuật chuyên sâu & Hướng dẫn học tập
│   ├── ENGINEERING_LOG.md       # Sổ tay ghi nhận quyết định kiến trúc (ADR 1 -> ADR 27)
│   ├── MARKET_DATA_FLOWS.md     # Bản đồ 4 luồng market data (@trade, !miniTicker@arr, @kline, @depth20)
│   ├── RUN_AND_TEST_GUIDE.md    # Hướng dẫn khởi chạy & kiểm thử từng phân hệ
│   └── NESTJS_TYPEORM_GUIDE.md  # Cẩm nang NestJS, TypeORM, Decorators & DI
├── quant-worker/                # Python Quant Worker độc lập (Single Alpha & BQSim Combo Runner)
├── src/
│   ├── api/                     # Các module tính năng (Feature Modules)
│   │   ├── account/             # Multi-Asset Wallet, Faucet, Double-Entry Ledger, Account Self-Audit
│   │   ├── market/              # Binance WS/REST, Kafka Producer, CandleStore, Backfill, UniverseService
│   │   ├── order/               # Tiếp nhận lệnh, Idempotency 2 tầng, RabbitMQ Order Queue, Paper/Live routing
│   │   ├── matching/            # Lazy In-Memory Orderbook, Dual-Mode Merger (Binance+Int), Trade Settlement
│   │   ├── bot/                 # Grid, Alpha Signal, Portfolio Rebalancer, BotAnalytics & Bot Self-Audit
│   │   ├── execution/           # AES-256-GCM Credentials, Binance Live/Testnet Adapter, Live Wallet & Kill Switch
│   │   ├── realtime/            # Centrifugo v5 Service, JWT Tokens, OrderbookThrottler, Event Bridge
│   │   ├── admin/               # Quản lý Admin & Đăng nhập JWT
│   │   ├── role/                # Phân quyền Role & Permission
│   │   └── upload/              # Xử lý upload media
│   ├── auth/                    # JWT Strategy, AccessTokenGuard, PermissionGuard
│   ├── config/                  # Environment (`environment.ts`), TypeORM DataSource, Swagger
│   ├── constant/                # Hằng số hệ thống, Enums (`trading.enum.ts`, `entity-name.ts`)
│   ├── decorator/               # Custom Decorators (`api.decorator.ts`, `swagger.decorator.ts`, `auth.decorator.ts`)
│   ├── dto/                     # Data Transfer Objects chia theo domain
│   ├── entities/                # TypeORM Entities (`account`, `ledger_entry`, `order`, `trade`, `bot_*`, `exchange_credential`, `*_snapshot`)
│   ├── helper/                  # Các service trợ giúp dùng chung
│   ├── job/                     # Scheduled Cron Jobs
│   ├── middleware/              # Error Handler tập trung, Request Logger Middleware
│   ├── migrations/              # 9 Migrations CSDL theo thứ tự versioning
│   ├── seeding/                 # Scripts khởi tạo dữ liệu mẫu ban đầu
│   ├── types/                   # Custom TypeScript types
│   ├── utils/                   # Hàm tiện ích (Date, Hash, BigNumber, String)
│   ├── app.module.ts            # Root Module
│   └── main.ts                  # Entry point của ứng dụng
├── docker-compose-dev.yml       # Cụm container Local (Postgres, Redis, RabbitMQ, Kafka, Centrifugo)
├── centrifugo.json              # File cấu hình namespace cho Centrifugo (`public`, `personal`)
├── .env.example                 # Mẫu biến môi trường chuẩn (khớp 100% với `environment.ts`)
├── package.json                 # Quản lý dependencies & scripts
└── GEMINI.md                    # File quy ước dự án cho AI & Developer
```

---

## 3. Lệnh vận hành (Commands)

### 3.1. Quản lý Hạ tầng (Docker Compose)
```bash
docker-compose -f docker-compose-dev.yml up -d
docker ps
docker-compose -f docker-compose-dev.yml down
```

### 3.2. Quản lý Ứng dụng & Database
```bash
npm.cmd install
npm.cmd run migration
npm.cmd run migration:revert
npm.cmd run migration:create --name=ten_migration
npm.cmd run seed
npm.cmd run start:dev
npm.cmd run build
```

### 3.3. Kiểm thử & Chất lượng Code
```bash
npm.cmd run test -- --runInBand
npm.cmd run test -- bot-analytics.service.spec.ts
npm.cmd run lint
npm.cmd run format
# Python quant-worker tests:
cd quant-worker && python -m unittest discover -s tests -v
```

---

## 4. Quy ước bắt buộc (DOs & DONTs)

### ✅ DO (Quy chuẩn Bắt Buộc Tuân Thủ):

1. **Chuẩn Tính toán Số học Tài chính (Financial Arithmetic)**:
   - **BẮT BUỘC dùng `BigNumber.js`** cho mọi phép cộng, trừ, nhân, chia, so sánh số dư, giá khớp, khối lượng, PnL, ROI% và Max Drawdown.
   - Các cột số dư/tài chính trong Database BẮT BUỘC định nghĩa kiểu `numeric(28, 8)`.
   - Trong DTO, số tiền BẮT BUỘC nhận dưới dạng chuỗi (`string`) và sử dụng custom decorator `@IsSwaggerFinancialDecimal()`.

2. **Chuẩn Toàn vẹn Dữ liệu, Sổ Cái Kép & Auditability**:
   - MỌI biến động số dư Paper (`faucet`, `lockBalance`, `unlockBalance`, `settleTrade`) BẮT BUỘC sinh bản ghi `LedgerEntry` trong DB Transaction với **Pessimistic Write Lock (`SELECT FOR UPDATE` / `pessimistic_write`)**.
   - MỌI lệnh từ Bot BẮT BUỘC gắn `botId` xuống `order.bot_id` và `trade.bot_id` để đảm bảo khả năng đối soát 100% qua `GET /api/bots/:id/audit`.

3. **Chuẩn Cách ly Tuyệt đối Paper vs Live Execution (`BINANCE_TESTNET` / `BINANCE_LIVE`)**:
   - Lệnh có `executionMode !== PAPER` **TUYỆT ĐỐI KHÔNG** khóa/trừ ví Paper (`account`) và **KHÔNG BAO GIỜ** đi vào `OrderBook` nội bộ (`MatchingService` có 2 lớp chắn).
   - API Secret bắt buộc mã hóa **AES-256-GCM** (`CREDENTIAL_ENCRYPTION_KEY`), không bao giờ trả về client, và mọi lệnh live phải qua Pre-Trade Risk Guard (`maxOrderNotionalUsdt` + `killSwitchEnabled`).

4. **Chuẩn Phân tầng Message Broker & Realtime**:
   - Kafka topic `market.ticks` / `market.candles` luôn partition theo `symbol`.
   - Giao dịch & tín hiệu Bot đi qua RabbitMQ (Durable queue, Manual Ack, Dead Letter Queue).
   - Sự kiện Bot Realtime (`bot.*`) phát lên `fintrade.events` $\rightarrow$ `RealtimeConsumerService` chuyển tiếp sang Centrifugo `personal:<userId>` (không tạo circular DI giữa `BotModule` và `RealtimeModule`).

5. **Tái sử dụng Custom Decorators & Chất lượng Code**:
   - Controller dùng `@IsAuthController(...)`, response dùng `@ApiHandleResponse()` / `@ApiPaginatedResponse()`, DTO dùng `@IsSwagger*()`.
   - Mỗi Service nghiệp vụ mới BẮT BUỘC có file Unit Test (`.spec.ts`) đi kèm và cập nhật ADR vào [`docs/ENGINEERING_LOG.md`](file:///d:/WORKSPACE/dsc/fintech/fintrade-be/docs/ENGINEERING_LOG.md).

---

### ❌ DONT (Những Điều Tuyệt Đối Cấm):

1. **CẤM DÙNG SỐ FLOAT JAVASCRIPT CHO TIỀN TỆ** (gây sai số IEEE 754 / Penny Leakage).
2. **CẤM GHI RAW TICK VÀO POSTGRESQL** (5,000 tick/s sẽ làm chết IOPS Database).
3. **CẤM UPDATE ĐÈ SỐ DƯ MÀ KHÔNG GHI SỔ CÁI**.
4. **CẤM BỎ QUA IDEMPOTENCY KEY TRONG LỆNH GIAO DỊCH** (và `newClientOrderId` cho lệnh Binance Live).
5. **CẤM ĐỂ LỆNH LIVE/TESTNET CHẠM VÀO INTERNAL ORDERBOOK HOẶC PAPER BALANCE**.
6. **CẤM TỰ Ý CÀI THÊM PACKAGE NGOÀI** khi thư viện sẵn có đã đáp ứng.
7. **CẤM DÙNG KIỂU `any` BỪA BÃI** và **CẤM `new Repository()`** (bắt buộc dùng NestJS DI).
