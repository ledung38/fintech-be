# Tài liệu Kiến trúc Luồng Dữ liệu Thị trường & Giao dịch (Market Data & Trade Flows)

Tài liệu này tổng hợp và phân biệt rõ ràng toàn bộ các luồng dữ liệu đang chạy giữa **Binance**, **FinTrade Backend (`fintrade-be`)**, **Python Quant Worker (`quant-worker`)** và **FinTrade Frontend (`fintrade-fe`)** nhằm tránh nhầm lẫn giữa thuật ngữ gốc của sàn Binance và khái niệm/API nội bộ của hệ thống.

---

## 1. Phân biệt nhanh 3 chỗ dễ nhầm nhất

### 1.1. `kline` vs `candles`
**Bản chất đều là cây nến OHLCV**, khác nhau ở tên gọi và mục đích sử dụng giữa 2 API:
- **`kline`**: Tên gọi gốc của **Binance** (`@kline_<interval>`, `GET /api/v3/klines`).
- **`candles`**: Tên gọi nội bộ của **FinTrade** (bảng PostgreSQL `market_candles`, Kafka topic `market.candles`, Centrifugo channel `public:candles:*`).
- **Tách 2 REST API trong `fintrade-be`**:
  - `GET /api/market/candles` → **cho FE vẽ Chart**: trả về lịch sử nến đã chốt **kèm cây nến đang chạy** (hỗ trợ cả `1s`).
  - `GET /api/market/klines` → **cho Python Bot warm-up**: **CHỈ trả về nến ĐÃ CHỐT (`isClosed = true`)** nhằm loại trừ tuyệt đối lỗi nhìn trước tương lai (*Lookahead Bias*).

### 1.2. Binance `@trade` vs FinTrade `trades`
Có **2 khái niệm `trade` hoàn toàn tách biệt** và **KHÔNG trộn lẫn nhau**:
- **① Binance `@trade` (Đầu vào thị trường ngoài)**: Giao dịch thật đang khớp trên sàn Binance. Ngay khi vào `BinanceIngestionService`, nó được chuẩn hóa thành **`MarketTick` (`ticks`)** và **KHÔNG** lưu vào bảng `trades` của FinTrade.
- **② FinTrade `trades` (Đầu ra của `MatchingService`)**: Giao dịch khớp lệnh **nội bộ của User / Bot trong FinTrade** (khớp chéo giữa 2 user hoặc khớp theo thanh khoản mô phỏng). Lưu bảng PostgreSQL `trades`, đẩy RabbitMQ `trade.executed`, hiển thị trên *Recent Trades* & *My Trades* ở FE.

### 1.3. `tick` vs `ticker` vs `tickers`
Trong `CandleAggregatorService`, toàn bộ giá mới nhất của thị trường nằm chung trong RAM Map `latestTicks` (mỗi phần tử là 1 `MarketTick`):
- `GET /api/market/ticker/:symbol` → lấy giá mới nhất của **1 coin** từ `latestTicks`.
- `GET /api/market/tickers` → lấy toàn bộ bảng giá mới nhất của **~400 coin Spot USDT** từ `latestTicks`.
- `public:ticks:<SYMBOL>` (Centrifugo WS) → đẩy realtime từng `MarketTick` của **1 coin** (chỉ phát cho nhóm coin featured `BTCUSDT`, `ETHUSDT`, `SOLUSDT` để tránh spam broker).

---

## 2. Sơ đồ tổng thể luồng dữ liệu

```mermaid
flowchart LR
    subgraph BINANCE["Binance Public Streams & REST"]
        MT["!miniTicker@arr (~400 coins, 1s)"]
        TR["@trade (BTC/ETH/SOL, ~50ms)"]
        KL["@kline_<iv> (Featured + Bot targets, 1-2s)"]
        REST["REST /api/v3/klines (Warmup/Backfill)"]
    end

    subgraph BE["FinTrade Backend (NestJS)"]
        ING["BinanceIngestionService"]
        AGG["CandleAggregatorService\n(RAM latestTicks + 1s candle + Monotonic Guard)"]
        STORE["CandleStoreService\n(RAM 1000 bars + Postgres market_candles)"]
        MATCH["MatchingService\n(In-Memory OrderBook + Paper Fills)"]
        ACC["AccountService\n(Double-Entry Ledger)"]
        RT["RealtimeConsumerService"]
    end

    subgraph BROKERS["Message Brokers & Gateway"]
        KAFKA_T["Kafka: market.ticks"]
        KAFKA_C["Kafka: market.candles\n(isClosed=true ONLY)"]
        RMQ["RabbitMQ: fintrade.events\n(order.*, trade.executed)"]
        CENT["Centrifugo WS\npublic:ticks | public:candles\npublic:orderbook | public:trades | personal"]
    end

    subgraph CONSUMERS["Clients & Workers"]
        PY["Python Quant Worker\n(BarCloseBarrier -> Alpha/Combo)"]
        FE["Next.js Frontend\n(/markets, /trade, /bots, /wallet)"]
    end

    MT --> ING
    TR --> ING
    KL --> ING
    REST --> STORE

    ING -->|"updateReferencePrice()"| AGG
    ING -->|"processTick()"| AGG
    ING -->|"sendTick()"| KAFKA_T
    ING -->|"handleExchangeKline() (all)"| AGG
    ING -->|"isClosed=true ONLY"| KAFKA_C
    ING -->|"isClosed=true ONLY"| STORE

    AGG -->|"onTick + onPriceUpdate"| MATCH
    AGG -->|"onTick (3 featured) + onCandle"| RT
    MATCH --> ACC
    MATCH -->|"trade.executed"| RMQ
    RMQ --> RT
    RT --> CENT

    KAFKA_C --> PY
    STORE -->|"GET /market/klines"| PY
    STORE -->|"GET /market/candles"| FE
    AGG -->|"GET /market/tickers"| FE
    CENT --> FE
```

---

## 3. Chi tiết từng luồng (Nguồn → Đường đi → Ai dùng?)

### 3.1. `!miniTicker@arr` (Giá tham chiếu toàn sàn ~400 coin)
- **Nguồn**: Binance WebSocket stream `!miniTicker@arr` (1 stream duy nhất cho cả sàn).
- **Tần suất**: ~1 gói/giây (mỗi gói là mảng ~400 object `{ s, c, o, h, l, v, q, E }`).
- **Phạm vi coin**: Toàn bộ ~400 cặp Spot USDT hợp lệ.
- **Đường đi**: `BinanceIngestionService` → `CandleAggregatorService.updateReferencePrice()` → cập nhật RAM `latestTicks` (áp dụng *Monotonic Timestamp Guard* để gói 1s không bao giờ ghi đè ngược lên gói `@trade` ~50ms).
- **Phục vụ BE hay FE**: **Chủ yếu BE, và gián tiếp FE qua REST** (*không* đẩy lên Centrifugo WS để tránh spam 400 msg/s):
  - **BE dùng trực tiếp**:
    - `MatchingService.onPriceUpdate()` → kích hoạt khớp lệnh Limit/Market cho ~400 altcoin.
    - `PortfolioRebalancerService.getBotPositions()` → tính `markPrice`, `marketValueUsdt`, `unrealizedPnl` cho `bot_position`.
  - **FE dùng gián tiếp** (qua `GET /api/market/tickers`):
    - `/markets`: Bảng giá 400 coin & bộ lọc Universe (`TOP10..TOP100`, `ALL`).
    - `/wallet`: Tính tổng tài sản quy đổi (`Est. Total Equity (USDT)`).
    - `/trade`: Thanh chọn symbol (`SymbolSelectorBar`).

### 3.2. Binance `@trade` $\rightarrow$ FinTrade `ticks`
- **Nguồn**: Binance WebSocket `<sym>@trade`.
- **Tần suất**: Liên tục theo từng lệnh khớp thật (~10–100+ gói/giây với BTC).
- **Thông số (`MarketTick`)**: `{ symbol, price, quantity, timestamp, tradeId, isBuyerMaker }`.
- **Phạm vi coin**: Chỉ **3 coin featured** (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`).
- **Đường đi**: `BinanceIngestionService` → `CandleAggregatorService.processTick()` + `MarketKafkaService.sendTick()`.
- **Phục vụ BE hay FE**: **Cả BE lẫn FE**:
  - **BE dùng**:
    - `CandleAggregatorService`: gom nến `1s` in-memory + cập nhật `latestTicks`.
    - `MatchingService.onTick()`: khớp lệnh độ trễ thấp (~50ms).
    - `Kafka market.ticks`: lưu trữ luồng tick thô theo dedicated partition từng coin.
  - **FE dùng** (qua Centrifugo WS `public:ticks:<SYMBOL>`):
    - `TradeTerminal`: cập nhật giá live trên Header, OrderBook mark price, và thực hiện **Optimistic Tick Patch** lên đầu nến `CandlestickChart`.

### 3.3. Binance `@kline_<interval>` $\rightarrow$ FinTrade `candles` / `klines`
- **Nguồn**:
  - **Live**: Binance WebSocket `<sym>@kline_1m|5m|15m|1h|4h|1d` (~1–2 giây/gói).
  - **Lịch sử**: Binance REST `GET /api/v3/klines` (chạy bởi `KlineBackfillService` lúc khởi động & sau reconnect).
- **Thông số (`Candlestick`)**: `{ symbol, interval, openTime, closeTime, open, high, low, close, volume, quoteVolume, tradesCount, isClosed }`.
- **Phạm vi coin hiện tại**: 3 coin featured × 6 khung + các altcoin được đăng ký động theo Bot đang chạy (`demandKlineTargets`).
- **Đường đi tách làm 2 nhánh** trong `BinanceIngestionService`:
  1. **Mọi gói (`isClosed = false` & `true`)**: `CandleAggregator.handleExchangeKline()` → `RealtimeConsumerService` → Centrifugo WS `public:candles:<SYMBOL>_<INTERVAL>`.
  2. **CHỈ khi đóng nến (`isClosed = true`)**:
     - → `CandleStoreService.saveClosedCandle()` (RAM Ring Buffer 1000 nến + PostgreSQL `market_candles`).
     - → `MarketKafkaService.sendCandle()` → Kafka topic `market.candles`.
- **Phục vụ BE hay FE**:
  - **FE dùng**: `GET /api/market/candles` + WS `public:candles:*` → vẽ và cập nhật `CandlestickChart` trên `/trade`.
  - **Python Quant Worker dùng**: `GET /api/market/klines` (warm-up) + Kafka `market.candles` (nhận bar close trigger qua `BarCloseBarrier`).

### 3.4. FinTrade `trades` (Khớp lệnh nội bộ hệ thống)
- **Nguồn**: Phát sinh từ `MatchingService` khi lệnh của User/Bot trong FinTrade được khớp.
- **Đường đi**: Lưu PostgreSQL bảng `trades` → quyết toán `AccountService` (`ledger_entries`) → bắn RabbitMQ `trade.executed` → `RealtimeConsumerService` & `BotService`.
- **Phục vụ BE hay FE**: **Cả BE lẫn FE**:
  - **BE dùng**: `AccountService` (quyết toán số dư), `GridTradingWorker` (đặt lệnh tầng đối ứng).
  - **FE dùng**:
    - `GET /api/matching/trades` + WS `public:trades:<SYMBOL>` → hiển thị băng *Recent Trades*.
    - `GET /api/matching/my-trades` + WS `personal:<userId>` → hiển thị *My Trades* và refresh số dư / lệnh mở.

---

## 4. Bảng tổng hợp so sánh nhanh

| Khái niệm | Bản chất / Nguồn | Tần suất | Phạm vi coin hiện tại | Phục vụ chính |
| :--- | :--- | :--- | :--- | :--- |
| **`!miniTicker@arr`** | Binance WS | ~1 gói/giây | ~400 Spot USDT | **BE** (Matching altcoin, PnL) + **FE** gián tiếp qua `GET /market/tickers` |
| **`@trade`** | Binance WS | ~10–100+ gói/giây | 3 featured (`BTC`, `ETH`, `SOL`) | **BE** (Nến `1s`, Matching nhanh, Kafka `market.ticks`) |
| **`ticks`** | Nội bộ FinTrade (`MarketTick`) | REST: snapshot; WS: ~50ms | REST: ~400 coin; WS: 3 featured | **FE** (Giá live Header/OrderBook/Chart Patch) + **BE** (`latestTicks`) |
| **`@kline_<iv>`** | Binance WS / REST | ~1–2s/gói; 1 gói chốt khi đóng nến | 3 featured + coin có Bot bật | **FE** (nến chạy + chốt) & **Python Bot** (chỉ nến chốt) |
| **`candles`** | Nội bộ FinTrade (`Candlestick`) | WS: ~1–2s; Kafka: khi đóng nến | 3 featured + coin có Bot bật | **FE** (`GET /candles`, WS `public:candles`) + **Bot** (`GET /klines`, Kafka `market.candles`) |
| **`trades`** | Nội bộ FinTrade (`MatchingService`) | Theo sự kiện khớp lệnh | Bất kỳ cặp nào có lệnh khớp | **BE** (Ledger, Grid Bot) + **FE** (*Recent Trades*, *My Trades*) |

---

## 5. Cơ chế đồng bộ Chart trên FE & Lưu ý về Altcoin

### 5.1. Hybrid Tick + Authoritative Kline Sync (trên `fintrade-fe`)
Để vừa có giá đầu nến nhảy mượt từng mili-giây khớp với Header, vừa đảm bảo OHLCV chuẩn 1:1 với Binance:
- **Source of Truth**: Luồng `public:candles` (`@kline`) chịu trách nhiệm chuẩn hóa toàn bộ `open`, `high`, `low`, `close`, `volume`, `openTime`, `closeTime` và sự kiện đóng nến (`isClosed: true`) — tự chữa lành (*self-healing*) nếu mạng rớt gói.
- **Optimistic Tick Patch** ([candle-sync.ts](file:///d:/WORKSPACE/dsc/fintech/fintrade-fe/src/modules/trade/utils/candle-sync.ts)): Với các khung khác `1s`, mỗi khi `public:ticks` về trong đúng cửa sổ `[openTime, closeTime]` của cây nến đang mở (`!isClosed`), FE tạm cập nhật `close`, mở rộng `high`/`low` bằng `BigNumber.js`, giữ nguyên `open`/`volume` và **tuyệt đối không tự tạo cây nến mới bằng đồng hồ client**.

### 5.2. On-Demand Altcoin Hydration & Infinite Historical Scroll
- Do giới hạn cứng **1,024 streams / 1 Binance WS connection**, `CandleStore` (RAM + PostgreSQL `market_candles`) chỉ warm-up thường trực cho 3 coin featured (`BTC/ETH/SOL`) × 6 khung (`1m, 5m, 15m, 1h, 4h, 1d`) + các altcoin đang có Bot bật (`demandKlineTargets`).
- **On-Demand Chart Hydration** (`KlineBackfillService.getChartCandles`): Khi FE mở bất kỳ altcoin nào trong ~400 cặp Spot USDT chưa có trong `CandleStore`, `GET /api/market/candles` tự động fallback gọi Binance REST (`/api/v3/klines`, tốn 2/6000 weight/phút) kèm short-lived RAM cache 10s + in-flight deduplication (không ghi rác DB).
- **Altcoin Live Fallback trên FE**: Với các altcoin không có WS `public:ticks`/`public:candles`, `TradeTerminal` poll nhẹ `GET /api/market/ticker/:symbol` (2s/lần, đọc O(1) từ RAM `!miniTicker@arr` — 0 tốn weight Binance) để nuôi **Hybrid Optimistic Tick** và tự rollover 2 cây nến mới khi vượt qua `closeTime`.
- **Infinite Historical Scroll (`endTime`)**: Khi người dùng kéo chart sang trái còn cách mép dữ liệu cũ `< 15` cây nến, `CandlestickChart` (`subscribeVisibleLogicalRangeChange`) gọi `GET /api/market/candles?endTime=<oldestOpenTime - 1>&limit=300` (BE tự fallback Binance REST nếu sâu hơn 1,000 nến DB), ghép nến cũ vào đầu mảng và dịch `visibleLogicalRange` đúng số cây chèn thêm để khung nhìn không bị giật.
