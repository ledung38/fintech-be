# Hướng Dẫn Cài Đặt CI/CD với GitHub Actions Self-Hosted Runner trên Home Server

Thiết kế **Split CI / CD** tối ưu cho Laptop Home Server (`dung@homeserver`, 4 cores, 15 GiB RAM, sau NAT không mở port):

```text
git push origin master (hoặc Run workflow thủ công)
        │
        ▼
[Job 1: CI — chạy trên GitHub ubuntu-latest]
  • BE: npm ci -> Jest 140 tests -> nest build + Python Quant 12 tests
  • FE: yarn install -> typecheck -> lint -> Jest 47 tests -> next build
  (Không tốn CPU/RAM laptop khi chạy test PR, hoàn toàn cô lập)
        │  PASS 100%
        ▼
[Job 2: CD — chạy trên Self-Hosted Runner tại homeserver]
  • Runner chủ động kết nối outbound HTTPS ra GitHub (0 port mở, 0 SSH key!)
  • rsync source sạch (bỏ qua .env) vào /home/dung/apps/fintrade/<service>
  • flock (/tmp/fintrade-deploy.lock) tuần tự hóa deploy BE & FE
  • Tag image cũ thành :rollback -> Build -> Migration (BE) -> Up (--no-deps)
  • Healthcheck qua Caddy 127.0.0.1:8080 -> báo PASS hoặc in lệnh rollback 3 giây
```

> ⚠️ **Nguyên tắc bảo mật bắt buộc với Self-Hosted Runner**:
> **CHỈ dùng Self-Hosted Runner cho Private Repository** (tuyệt đối không gắn vào Public Repo vì người lạ có thể mở PR chạy lệnh tùy ý). Ngoài ra, workflow đã tách Job `deploy-homeserver` chỉ chạy trên `push` vào `master` (hoặc `workflow_dispatch`), không bao giờ chạy trên `pull_request`.

---

## Bước 1: Cài `rsync` & Kiểm tra quyền Docker của user `dung`

Chạy trên `homeserver` (qua SSH Tailscale):
```bash
sudo apt-get update && sudo apt-get install -y rsync curl jq

# Đảm bảo user dung chạy được docker không cần sudo
docker ps

# Copy deploy-service.sh mới vào /home/dung/scripts/
cp /home/dung/apps/fintrade/fintrade-be/deploy/scripts/deploy-service.sh /home/dung/scripts/
chmod +x /home/dung/scripts/deploy-service.sh
```

---

## Bước 2: Cài đặt GitHub Actions Self-Hosted Runner trên `homeserver`

> Nếu 2 repo (`fintrade-be`, `fintrade-fe`) nằm trong **cùng 1 GitHub Organization**, bạn chỉ cần cài **1 Runner ở cấp Organization**.
> Nếu 2 repo nằm trong **tài khoản GitHub cá nhân**, cài **2 thư mục Runner nhẹ** (`actions-runner-be` & `actions-runner-fe` — mỗi runner chỉ tốn ~60–80 MB RAM idle).

### 2.1. Cài Runner cho `fintrade-be`
1. Trên GitHub vào repo `fintrade-be` $\rightarrow$ **Settings** $\rightarrow$ **Actions** $\rightarrow$ **Runners** $\rightarrow$ **New self-hosted runner** $\rightarrow$ chọn **Linux / x64** và copy `TOKEN`.
2. Chạy trên `homeserver`:
```bash
mkdir -p /home/dung/apps/actions-runner-be && cd /home/dung/apps/actions-runner-be

# Tải bản Runner mới nhất từ GitHub (hoặc dùng đúng lệnh tải trên trang GitHub Settings)
RUNNER_VER="$(curl -fsSL https://api.github.com/repos/actions/runner/releases/latest | jq -r '.tag_name' | sed 's/^v//')"
curl -fsSLO "https://github.com/actions/runner/releases/download/v${RUNNER_VER}/actions-runner-linux-x64-${RUNNER_VER}.tar.gz"
tar xzf "actions-runner-linux-x64-${RUNNER_VER}.tar.gz"
rm -f "actions-runner-linux-x64-${RUNNER_VER}.tar.gz"

# Đăng ký Runner với đúng label `homeserver` (khớp với workflow ci-cd.yml!)
./config.sh \
  --url https://github.com/<USERNAME>/fintrade-be \
  --token <PASTE_BE_RUNNER_TOKEN> \
  --name homeserver-be \
  --labels homeserver \
  --unattended

# Cài làm systemd service tự khởi động cùng Ubuntu dưới user dung
sudo ./svc.sh install dung
sudo ./svc.sh start
sudo ./svc.sh status
```

### 2.2. Cài Runner cho `fintrade-fe`
Lặp lại tương tự với token của repo `fintrade-fe`:
```bash
mkdir -p /home/dung/apps/actions-runner-fe && cd /home/dung/apps/actions-runner-fe

RUNNER_VER="$(curl -fsSL https://api.github.com/repos/actions/runner/releases/latest | jq -r '.tag_name' | sed 's/^v//')"
curl -fsSLO "https://github.com/actions/runner/releases/download/v${RUNNER_VER}/actions-runner-linux-x64-${RUNNER_VER}.tar.gz"
tar xzf "actions-runner-linux-x64-${RUNNER_VER}.tar.gz"
rm -f "actions-runner-linux-x64-${RUNNER_VER}.tar.gz"

./config.sh \
  --url https://github.com/<USERNAME>/fintrade-fe \
  --token <PASTE_FE_RUNNER_TOKEN> \
  --name homeserver-fe \
  --labels homeserver \
  --unattended

sudo ./svc.sh install dung
sudo ./svc.sh start
sudo ./svc.sh status
```

---

## Bước 3: Kiểm tra Runner Online & Chạy Thử Auto-Deploy

1. Vào GitHub $\rightarrow$ **Settings $\rightarrow$ Actions $\rightarrow$ Runners** của cả 2 repo: thấy trạng thái **`Idle`** (chấm xanh) kèm label `self-hosted`, `linux`, `x64`, `homeserver`.
2. **Test Deploy thủ công lần đầu (không cần tạo commit giả)**:
   - Vào tab **Actions** $\rightarrow$ chọn **FinTrade Backend CI/CD** (hoặc **FinTrade Frontend CI/CD**) $\rightarrow$ bấm **Run workflow** (có thể tích `deploy_quant` nếu muốn build lại Python Quant Worker).
   - Quan sát luồng: `CI` xanh trên GitHub $\rightarrow$ `CD — Deploy to homeserver` tự chạy trên laptop ở nhà $\rightarrow$ tự chạy `migration:prod` $\rightarrow$ recreate container $\rightarrow$ verify `http://127.0.0.1:8080/api/health` PASS!
3. **Từ lần sau**: chỉ cần `git push origin master` (hoặc merge PR vào `master`) $\rightarrow$ hệ thống tự test và tự deploy về nhà.

> 💡 **Lưu ý nhánh của `fintrade-fe`**: Hiện cả BE & FE đều tự deploy khi push vào `master`. Nếu nhánh `master` chưa tồn tại ở `fintrade-fe`, bạn chỉ cần tạo/đẩy `git checkout -b master && git push -u origin master`.

---

## Bước 4: Rollback Khẩn Cấp (Trong 3 Giây)

Mỗi lần deploy, `/home/dung/scripts/deploy-service.sh` đều lưu lại tag image ổn định trước đó (`fintrade-be:rollback` / `fintrade-fe:rollback`). Nếu bản mới gặp lỗi nghiệp vụ, SSH vào `homeserver` chạy:

```bash
# Rollback Backend
/home/dung/scripts/deploy-service.sh rollback be

# Rollback Frontend
/home/dung/scripts/deploy-service.sh rollback fe
```

*(Lưu ý: Nếu migration mới vừa thay đổi schema không tương thích ngược, chạy thêm `docker compose run --rm --no-deps fintrade-be node ./node_modules/typeorm/cli.js migration:revert -d ./dist/config/database.config.js` trước khi rollback).*

---

## Bước 5: Xem Log & Bảo Trì Runner

```bash
# Tìm tên chính xác của systemd service Runner
systemctl list-units --type=service | grep actions.runner

# Xem log realtime của Runner
journalctl -u 'actions.runner.*' -f

# Kiểm tra RAM của Runner (mỗi service chỉ ~60-80MB khi idle)
ps aux | grep Runner.Listener
```
