# Hướng Dẫn Deploy FinTrade lên Home Server (Ubuntu 24.04 + Docker + Tailscale Serve HTTPS)

Runbook chuẩn mực từng bước cho server `dung@homeserver` (`/home/dung/{infra,apps,scripts}`), không mở port router, không để Docker bypass UFW, tự động cấp chứng chỉ HTTPS + WSS qua **Tailscale Serve**.

---

## Bước 0: Bật HTTPS trên Tailscale Admin Console & Lấy Domain

1. Mở [Tailscale Admin Console → DNS](https://login.tailscale.com/admin/dns):
   - Bật **MagicDNS**.
   - Bật **HTTPS Certificates** (bắt buộc để `tailscale serve` tự động cấp TLS Let's Encrypt).
2. Trên `homeserver` (qua SSH), lấy đúng FQDN của máy:
   ```bash
   tailscale status --self --json | grep -o '"DNSName": "[^"]*"'
   # Ví dụ trả về: "DNSName": "homeserver.tail12345.ts.net."
   # Bỏ dấu chấm cuối -> TAILSCALE_DOMAIN=homeserver.tail12345.ts.net
   ```

---

## Bước 1: Bật Log Rotation toàn cục cho Docker (Bảo vệ ổ NVMe)

```bash
sudo cp /home/dung/apps/fintrade/fintrade-be/deploy/daemon.json /etc/docker/daemon.json
sudo systemctl restart docker
```

---

## Bước 2: Chuẩn bị Cấu trúc Thư mục & Clone Source

```bash
mkdir -p /home/dung/{infra,apps/fintrade,scripts,backups/postgres}

# Clone 2 repo vào /home/dung/apps/fintrade/
cd /home/dung/apps/fintrade
git clone <URL_REPO_FINTRADE_BE> fintrade-be
git clone <URL_REPO_FINTRADE_FE> fintrade-fe

# (Tùy chọn nếu dùng Quant Worker + BQSim)
# git clone <URL_REPO_BQSIM> BQSim
mkdir -p /home/dung/apps/fintrade/BQSim

# Copy cấu hình tầng Infra, App Compose và Ops Scripts
cp -r /home/dung/apps/fintrade/fintrade-be/deploy/infra/* /home/dung/infra/
cp /home/dung/apps/fintrade/fintrade-be/deploy/infra/.env.example /home/dung/infra/.env
cp /home/dung/apps/fintrade/fintrade-be/deploy/apps/fintrade/docker-compose.yml /home/dung/apps/fintrade/
cp /home/dung/apps/fintrade/fintrade-be/deploy/apps/fintrade/.env.example /home/dung/apps/fintrade/.env
cp /home/dung/apps/fintrade/fintrade-be/deploy/scripts/*.sh /home/dung/scripts/
chmod +x /home/dung/scripts/*.sh
```

---

## Bước 3: Sinh Secrets & Điền `.env` (Tuyệt đối không dùng password mẫu!)

Sinh các chuỗi bí mật ngẫu nhiên ngay trên server:
```bash
echo "DB_PASSWORD=$(openssl rand -base64 24 | tr -dc A-Za-z0-9)"
echo "RABBITMQ_PASS=$(openssl rand -base64 24 | tr -dc A-Za-z0-9)"
echo "CENTRIFUGO_API_KEY=$(openssl rand -hex 24)"
echo "CENTRIFUGO_TOKEN_SECRET=$(openssl rand -hex 24)"
echo "CENTRIFUGO_ADMIN_SECRET=$(openssl rand -hex 24)"
echo "CREDENTIAL_ENCRYPTION_KEY=$(openssl rand -hex 32)"
echo "JWT_SECRET=$(openssl rand -hex 32)"
```

Chỉnh sửa 2 file `.env` (đảm bảo `DB_PASSWORD`, `RABBITMQ_PASS`, `CENTRIFUGO_*` **khớp nhau giữa 2 file**, và thay `YOUR-TAILNET` bằng domain Tailscale ở Bước 0):
```bash
nano /home/dung/infra/.env
nano /home/dung/apps/fintrade/.env

# Khóa quyền đọc file chứa secrets
chmod 600 /home/dung/infra/.env /home/dung/apps/fintrade/.env
```

> **Quan trọng**: Sao lưu riêng giá trị `CREDENTIAL_ENCRYPTION_KEY` vào Password Manager cá nhân! Nếu mất key này sau khi đã lưu Binance API Key, bạn sẽ không thể giải mã lại.

---

## Bước 4: Khởi động Tầng Hạ tầng (`infra/`)

```bash
cd /home/dung/infra
docker compose up -d

# Chờ ~25s và kiểm tra toàn bộ 6 container đều healthy
docker compose ps
```

Xác minh **không có port nào bị mở ra `0.0.0.0`** (chống Docker bypass UFW):
```bash
ss -tulpn | grep -E '8080|5432|15672|9092|6379|8000'
# Mong đợi: chỉ thấy 127.0.0.1:8080, 127.0.0.1:5432, 127.0.0.1:15672 (KHÔNG có 0.0.0.0 hoặc [::]!)
```

---

## Bước 5: Build, Migrate, Seed & Khởi chạy Tầng Ứng dụng (`apps/fintrade/`)

```bash
cd /home/dung/apps/fintrade

# 1. Build image production (lần đầu mất ~2-4 phút trên Skylake 4 core)
docker compose build fintrade-be fintrade-fe

# 2. Chạy toàn bộ 9 Database Migrations (idempotent)
docker compose run --rm --no-deps fintrade-be npm run migration:prod

# 3. Seed tài khoản Super Admin ban đầu (chỉ cần chạy 1 lần đầu)
docker compose run --rm --no-deps fintrade-be npm run seed:prod
# Default Super Admin: admin / Admin@123 (hãy đổi mật khẩu ngay sau khi đăng nhập!)

# 4. Bật FinTrade Backend & Frontend
docker compose up -d fintrade-be fintrade-fe

# (Tùy chọn: nếu muốn chạy thêm Python Quant Worker)
# docker compose --profile quant up -d --build quant-worker

# 5. Kiểm tra trạng thái & health
docker compose ps
curl -fsS http://127.0.0.1:8080/api/health
```

---

## Bước 6: Bật Tailscale Serve (HTTPS + WSS Tự Động, Zero Port-Forwarding)

```bash
sudo tailscale serve --bg http://127.0.0.1:8080

# Kiểm tra trạng thái Serve
tailscale serve status
```

Mở trình duyệt trên laptop hoặc điện thoại (đang bật Tailscale) và truy cập:
- **FinTrade Terminal**: `https://homeserver.<tailnet>.ts.net`
- **Swagger API Docs**: `https://homeserver.<tailnet>.ts.net/api-docs`
- Kiểm tra nhanh các tính năng:
  1. Vào `/trade` $\rightarrow$ thấy nến BTCUSDT, OrderBook hợp nhất, và tick nhảy realtime qua `wss://`.
  2. Đăng nhập (`admin` / `Admin@123`) $\rightarrow$ vào `/bots` thấy badge **`WS LIVE`** sáng xanh!
  3. Vào `/wallet` $\rightarrow$ nạp Faucet Paper hoặc gắn Binance Testnet API Key.

---

## Bước 7: Cài Cron Backup PostgreSQL & Dọn Rác Docker Tự Động

```bash
crontab -e
```
Thêm 2 dòng sau:
```cron
0 3 * * * /home/dung/scripts/backup-postgres.sh >> /home/dung/backups/backup.log 2>&1
0 4 * * 0 /home/dung/scripts/docker-prune.sh >> /home/dung/backups/prune.log 2>&1
```

---

## Bước 8: Thao tác Vận hành Thường Ngày

- **Deploy bản code mới (1 lệnh)**:
  ```bash
  /home/dung/scripts/deploy-fintrade.sh
  # Hoặc kèm Quant Worker:
  /home/dung/scripts/deploy-fintrade.sh --quant
  ```
- **Xem RAM & CPU toàn bộ stack**:
  ```bash
  docker stats --no-stream
  sensors
  ```
- **Mở RabbitMQ Management UI hoặc DBeaver từ laptop (qua SSH tunnel bảo mật)**:
  ```bash
  ssh -L 15672:127.0.0.1:15672 -L 5432:127.0.0.1:5432 dung@homeserver
  # Sau đó mở http://localhost:15672 trên trình duyệt máy cá nhân
  ```
- **Tắt `tailscale serve` khi bảo trì**:
  ```bash
  sudo tailscale serve reset
  ```
