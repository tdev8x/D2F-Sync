<div align="center">

# D2F-Sync

**Docker to Filen Sync** · [TDev Team](https://tdev.ovh)

Sao lưu dữ liệu Docker trên Ubuntu, đặt lịch đồng bộ và khôi phục thử từ giao diện tiếng Việt.

[Cài từ GitHub](#cài-từ-github) · [Bản sao đầu tiên](#hướng-dẫn-sử-dụng) · [Khôi phục](#khôi-phục-dữ-liệu) · [Tải D2F Decrypt](https://github.com/tdev8x/D2F-Sync/releases/tag/decrypt-v1.0.0)

</div>

<p align="center">
  <img src="docs/images/tong-quan.png" width="960" alt="Tổng quan các tác vụ, lịch chạy và kết quả sao lưu trong bảy ngày với dữ liệu mẫu">
</p>

<p align="center"><sub>Màn hình tổng quan với dữ liệu mẫu trong bảy ngày.</sub></p>

D2F-Sync giúp bạn chọn dữ liệu cần giữ, sao lưu theo lịch và kiểm tra xem bản sao có thể dùng để phục hồi hay không. Bạn có thể lưu trên máy chủ, gửi sang kho khác qua Rclone hoặc dùng cả hai.

| Công việc | D2F-Sync hỗ trợ |
| --- | --- |
| Chọn nguồn | Thư mục, Docker volume, dữ liệu gắn vào container, tệp Compose và bản xuất PostgreSQL, MariaDB hoặc Redis. |
| Chọn nơi lưu | Filen, S3, WebDAV, SFTP, Local và Crypt qua Rclone. |
| Tự động hóa | Đặt lịch theo múi giờ, xem trước ba lần chạy tiếp theo và theo dõi tiến độ từng phiên. |
| Bảo vệ dữ liệu | Tạo gói 7-Zip có mật khẩu hoặc mã hóa tệp bằng AES-256-GCM. Xác minh chữ ký và mã SHA-256. |
| Khôi phục | Quét kho, xem trước kế hoạch, xuất sang thư mục riêng và diễn tập ứng dụng trước khi chuyển dịch vụ. |

> **Khi bạn chọn container**, D2F-Sync sao lưu dữ liệu trên các mount được hỗ trợ. Hãy giữ thêm tệp Compose, thông tin phiên bản image và các cấu hình cần thiết để dựng lại ứng dụng.

## Cài từ GitHub

Chuẩn bị máy Ubuntu có Git, Docker Engine và Docker Compose v2 hỗ trợ `up --wait`. Cài từ mã nguồn cần Internet để dựng image. Dùng thư mục cài đặt nằm ngoài vùng dữ liệu cần sao lưu.

### 1. Lấy mã nguồn

```bash
git clone https://github.com/tdev8x/D2F-Sync.git
cd D2F-Sync
```

<details>
<summary><strong>Nếu dùng bộ cài ngoại tuyến</strong></summary>

Thay bước clone bằng các lệnh sau trong thư mục chứa gói Ubuntu và `SHA256SUMS`. Ví dụ dùng ARM64. Với máy x86-64, thay `arm64` bằng `amd64`. Chỉ giải nén sau khi kiểm tra đúng mã của gói cần dùng.

```bash
sha256sum --ignore-missing -c SHA256SUMS
mkdir -m 700 rclone-v2
tar -xzf rclone-backup-v2-ubuntu-arm64.tar.gz -C rclone-v2
cd rclone-v2
```

Gói Ubuntu chứa image nén. Giữ tệp image đúng kiến trúc cạnh `install.sh` để trình cài nhận diện.

</details>

### 2. Kiểm tra đường dẫn và khởi động

Trình cài tạo `.env` nếu tệp chưa tồn tại. Kiểm tra các giá trị mặc định trước khi chạy, nhất là trên máy đã có dữ liệu.

| Biến | Mặc định | Mục đích |
| --- | --- | --- |
| `SOURCE_ROOT` | `/srv` | Thư mục nguồn đã có trên máy chủ |
| `VOLUME_ROOT` | `<DockerRootDir>/volumes` | Docker volume dùng trình điều khiển local |
| `BACKUP_ROOT` | `/var/backups/rclone-v2` | Kho bản sao cục bộ |
| `RESTORE_ROOT` | `/var/lib/rclone-restore-v2` | Thư mục xuất dữ liệu khôi phục |
| `PORT` | `8788` | Cổng giao diện trên `127.0.0.1` |

> [!IMPORTANT]
> Dùng các đường dẫn tuyệt đối, tách biệt và không lồng nhau. Trình cài đặt chủ sở hữu của `BACKUP_ROOT` và `RESTORE_ROOT` thành `root:root` với quyền `700`, kể cả khi hai thư mục đã tồn tại. Chỉ dùng thư mục dành riêng cho D2F-Sync.

```bash
sudo bash install.sh
sudo docker compose ps
curl -fsS http://127.0.0.1:8788/health/ready
sudo cat runtime/web/setup-token
```

Trình cài khởi động giao diện web, tiến trình sao lưu và các dịch vụ đọc danh mục Docker. Image ứng dụng mang tên `local/rclone-backup:2-dev`. Sau khi sửa `.env`, chạy lại `sudo bash install.sh` khi không có tác vụ đang chạy.

### 3. Đăng nhập lần đầu

Từ máy cá nhân, thay `user@may-ubuntu` bằng tài khoản SSH và địa chỉ máy chủ. Giữ cửa sổ này mở trong lúc sử dụng.

```bash
ssh -N -L 8788:127.0.0.1:8788 user@may-ubuntu
```

Mở [D2F-Sync trên máy cá nhân](http://127.0.0.1:8788), nhập mã thiết lập vừa đọc trên máy chủ rồi đặt tên quản trị và mật khẩu từ 12 ký tự. Mã có hiệu lực **24 giờ** và chỉ dùng một lần.

<details>
<summary><strong>Màn hình đăng nhập và cách xử lý lỗi cài đặt</strong></summary>

<p align="center">
  <img src="docs/images/dang-nhap.png" width="760" alt="Màn hình đăng nhập D2F-Sync">
</p>

- **Mã hết hạn trước khi tạo tài khoản** — Dừng dịch vụ `web`, chuyển tệp `runtime/web/setup-token` cũ tới nơi riêng rồi khởi động lại `web` để cấp mã mới. Khi đã có tài khoản, dùng thông tin đăng nhập đã tạo.
- **Lỗi `PermissionError` khi ghi bản sao** — Kiểm tra chủ sở hữu của hai thư mục đích. Worker chạy bằng root với `cap_drop: ALL`. Sau khi kiểm tra đường dẫn, chạy lại `sudo bash install.sh` để khôi phục quyền.
- **Thiếu nguồn dữ liệu** — Kiểm tra bind mount trong `SOURCE_ROOT` và volume local. Docker rootless, volume từ plugin và hệ thống tệp mạng cần được kiểm thử riêng.

</details>

## Hướng dẫn sử dụng

### Tạo bản sao đầu tiên

1. **Kết nối → Thêm kết nối**. Chọn kho lưu trữ. Với Filen, nhập email, mật khẩu và API key theo [hướng dẫn Rclone](https://rclone.org/filen/). Dùng **Kiểm tra quyền** trong một thư mục thử. Chỉ chọn thử ghi hoặc xóa khi bạn muốn kiểm tra các quyền đó.
2. **Quản trị → Xuất kết nối và khóa**. Nếu cần mã hóa, hãy tạo khóa trước khi xuất. Đặt mật khẩu riêng từ 14 ký tự và cất gói khôi phục ngoài máy chủ. Xuất lại gói sau mỗi lần thêm hoặc đổi khóa.
3. **Tác vụ → Tạo tác vụ**. Chọn nguồn, nơi lưu và định dạng bản sao. Với dữ liệu đang được ghi, dùng bản xuất nhất quán của cơ sở dữ liệu hoặc dừng dịch vụ đã được phép.
4. **Chạy ngay → Lịch sử → Chi tiết**. Kiểm tra kết quả từng đích. Sau phiên đầu tiên, lưu khóa công khai và dấu vân tay từ **Khóa ký máy này** qua một kênh tin cậy.
5. **Khôi phục → Quét kho**. Chọn bản vừa tạo và khôi phục thử vào thư mục riêng. Khi đã kiểm tra được dữ liệu, quay lại tác vụ, chọn múi giờ như `Asia/Ho_Chi_Minh` và xem ba lần chạy tiếp theo trước khi bật lịch.

Mở **Hướng dẫn** trong giao diện để tra cứu từng thao tác.

<details>
<summary><strong>Đặt lịch và tìm đúng phiên sao lưu trong kho</strong></summary>

<p align="center">
  <img src="docs/images/lich-chay.png" width="480" alt="Cấu hình tác vụ chạy hằng ngày lúc 02 giờ 30 theo giờ Việt Nam">
</p>

Mỗi phiên nằm tại `<thư mục>/rclone-backup/v2/<host>/jobs/<job>/runs/<run>`. Ba phần `host`, `job` và `run` là mã định danh dạng hex. Để biết container nào đã được sao lưu, mở **Lịch sử → Chi tiết** hoặc đọc thông tin nguồn trong `manifest.json`.

- `manifest.json` ghi nhận container, service, image, digest và mount. Các trường `job_name`, `local_folder` và `cloud_folder` cũng có trong `latest.json` cạnh `runs`.
- Worker ghi các gói dữ liệu, kiểm tra nội dung, công bố manifest rồi ghi dấu `COMPLETE`. Với đích đám mây, worker dùng Rclone để đọc lại nội dung.
- Kết nối **Local** trong giao diện dùng thư mục con `.remote-test/<tên remote>` bên trong `BACKUP_ROOT`.

</details>

<details>
<summary><strong>Chọn nguồn Docker và cấp quyền cho thư mục dự án</strong></summary>

Trong **Tác vụ → Tạo tác vụ → Nguồn**, tìm theo tên hoặc đường dẫn và đánh dấu nhiều mục. **Đo dung lượng** cộng kích thước tệp trước khi nén, dừng sau khoảng 2 giây hoặc 50.000 mục. Dấu ≥ cho biết phép đo chưa hoàn tất.

- **Volumes** hiển thị dữ liệu local có thư mục `_data` và tên container đang sử dụng. Chọn volume độc lập nếu container còn gắn Docker socket.
- **Container** thu tất cả mount hỗ trợ. Dòng bị khóa hiển thị lý do. Sau khi tạo lại container, hãy kiểm tra ID và chọn lại.
- **Thư mục** cho phép chọn cả gốc hoặc mở từng cấp. Các thư mục ẩn vẫn nằm trong bản sao cả cây. Mã hóa bản sao nếu có tệp cấu hình hoặc khóa. Unix socket mặc định được bỏ qua có cảnh báo; symlink/FIFO mặc định bị từ chối. Mở **Chính sách filesystem** để cấu hình loại trừ chính xác. Symlink không bao giờ được đi theo. Xem [chính sách filesystem](docs/filesystem-policy.md) để biết giới hạn, cách xử lý log và triển khai.
- **Database** liệt kê profile nguồn đã cấu hình trong **Quản trị → Profile database**. Cảnh báo dựa trên tên image và trạng thái container, có thể bỏ sót image tùy chỉnh. Dùng dump cho cơ sở dữ liệu đang chạy.

Ở **Nơi lưu**, dùng **Duyệt nơi lưu** hoặc **Duyệt cloud** để chọn đích. **Tạo và chọn** tạo thư mục ngay. Một số dịch vụ cloud chỉ hiện thư mục sau khi có tệp.

Khi cần diễn tập, thêm tệp Compose với đường dẫn tương đối trong `SOURCE_ROOT`. Chọn cả container có mount dữ liệu để ánh xạ service vào gói sao lưu.

Để thêm dự án ngoài `SOURCE_ROOT`, tạo `compose.override.yaml` cạnh `compose.yaml` trên máy triển khai. Ví dụ dưới đây cấp quyền cho đúng một dự án.

```yaml
services:
  worker:
    environment:
      PROJECT_ROOTS: '{"demo":"/opt/demo"}'
    volumes:
      - type: bind
        source: /opt/demo
        target: /projects/demo
        read_only: true
        bind: {create_host_path: false}
```

Mỗi khóa trong `PROJECT_ROOTS` cần một mount riêng ở `/projects/<khóa>` với đúng đường dẫn nguồn đã khai báo. Chọn đường dẫn thực, tách biệt với runtime, kho sao lưu, nơi khôi phục, Docker volumes và các gốc khác. Giữ nguyên khóa khi đã có lịch sao lưu. Chỉ cấp quyền cho thư mục cần dùng. Tránh gắn toàn bộ `/` hoặc `/opt`. Kiểm tra bằng `docker compose config --quiet`, sau đó chạy `docker compose up -d --no-deps worker` khi không có phiên đang chạy. Nếu dùng tùy chọn `-f`, thêm cả `-f compose.override.yaml`.

</details>

<details>
<summary><strong>Chọn định dạng và quản lý khóa mã hóa</strong></summary>

| Lựa chọn | Cách sử dụng |
| --- | --- |
| 7-Zip có mật khẩu | Vào **Tác vụ → Nơi lưu → Định dạng bản sao**. Chọn mật khẩu đã lưu hoặc tạo mật khẩu 14–96 ký tự. Tên tệp bên trong gói cũng được mã hóa. |
| Khóa archive | Tạo khóa trong **Quản trị** rồi chọn trong tác vụ. Dữ liệu được mã hóa ngay trên tệp `.tar.gz.enc` bằng AES-256-GCM. Manifest được ký Ed25519 và bảo vệ bằng khóa. |
| Khóa công khai X25519 | Chọn **Quản trị → Tạo khóa công khai** rồi chọn khóa trong tác vụ. Khóa riêng nằm trong kho khóa và gói khôi phục. |
| Khóa từ mật khẩu | Chọn **Quản trị → Tạo khóa từ mật khẩu**. D2F-Sync dùng scrypt để tạo khóa 256 bit và lưu khóa để tác vụ theo lịch có thể chạy tự động. |

**Xoay khóa archive** tạo khóa mới cho các bản sao tiếp theo và giữ khóa cũ để đọc dữ liệu trước đó. **Ngừng khóa archive** gỡ khóa khỏi kho khóa. Hệ thống chặn thao tác nếu tác vụ còn dùng khóa hoặc đây là khóa cuối cùng.

Trước khi ngừng khóa, xuất gói khôi phục và thử mở một bản cũ. Mất khóa cần thiết có thể khiến bạn không đọc lại được dữ liệu.

</details>

## Khôi phục dữ liệu

Chọn **Khôi phục → Quét kho** để xem tên tác vụ, thời điểm sao lưu, máy nguồn, kho, dung lượng, số gói và kiểu mã hóa. Mở **Thông tin kỹ thuật** để kiểm tra đường dẫn thật.

| Bạn cần làm gì? | Công cụ phù hợp |
| --- | --- |
| Khôi phục thư mục kèm quyền và thông tin tệp Linux | Dùng **Khôi phục → Xem trước** trong D2F-Sync. Chọn thư mục mới trong `RESTORE_ROOT`. |
| Lấy tệp từ gói `.7z` | Dùng 7-Zip, nhập mật khẩu rồi mở tiếp `data.tar.gz`. Giải nén mỗi gói vào một thư mục riêng. |
| Mở `.tar.gz.enc` trên máy khác | Dùng [D2F Decrypt cho Windows và Linux](https://github.com/tdev8x/D2F-Sync/releases/tag/decrypt-v1.0.0) cùng manifest hoặc gói khóa phù hợp. |
| Dựng lại dịch vụ Docker | Khôi phục sang vùng riêng, kiểm tra dữ liệu và diễn tập ứng dụng trước khi chuyển lưu lượng. |

<details>
<summary><strong>Giải mã ngoại tuyến bằng D2F Decrypt</strong></summary>

Trong **Khôi phục → Giải mã ngoại tuyến**, chọn bản phù hợp với máy mở tệp. Trên Windows x64, mở **D2F-Decrypt.exe**. Trên Linux desktop x64 hoặc ARM64, giải nén gói tải về rồi mở **D2F-Decrypt**. Các bản dựng sẵn có giao diện tiếng Việt và không yêu cầu cài Python.

1. Đặt `manifest.json` cùng thư mục với các tệp `.tar.gz.enc` của cùng một phiên. Bấm **Chọn tệp**.
2. Nhập mật khẩu tạo khóa nếu công cụ nhận dạng được khóa `pp2-`. Nếu được yêu cầu dùng gói khóa, chọn `rclone-v2-keys.txt` và nhập mật khẩu đã đặt khi xuất gói.
3. Bấm **Giải mã → Mở thư mục**. Tệp `.tar.gz` nằm trong thư mục `Da-giai-ma` cạnh bản sao, trừ khi bạn chọn nơi lưu khác. Hãy bảo vệ tệp đã giải mã và lưu gói khóa ở nơi riêng.

**Dùng dòng lệnh**

Trên máy có Python 3 và thư viện `cryptography`, đặt [d2f_decrypt.py](app/d2f_decrypt.py) cùng các tệp cần xử lý. Ví dụ này xuất dữ liệu vào `ket-qua` rồi liệt kê nội dung gói đã giải mã.

```bash
python3 d2f_decrypt.py --bundle rclone-v2-keys.txt -o ket-qua data-1.tar.gz.enc
tar -tzf ket-qua/data-1.tar.gz
```

Gói khóa được xuất ở **Quản trị → Xuất kết nối và khóa**. Hãy chọn gói chứa đúng khóa lưu trữ hoặc khóa riêng X25519 và nhập mật khẩu của gói. Riêng khóa `pp2-`, có thể thay `--bundle rclone-v2-keys.txt` bằng `--manifest manifest.json` và nhập mật khẩu tạo khóa. Khóa `pp-` đời trước cần gói khôi phục. Công cụ kiểm tra xác thực AES-GCM trước khi xuất tệp, giữ nguyên bản mã và từ chối ghi đè.

**Phân phối công cụ trong WebUI**

Giao diện liệt kê các tệp trong `runtime/downloads/` hoặc thư mục do `D2F_DOWNLOADS_DIR` chỉ định. Thư mục này được gắn chỉ đọc vào dịch vụ web. Chỉ dùng tệp từ nguồn tin cậy. Xem [hướng dẫn dựng bản Windows](docs/decrypt.md#windows-x64) và [Linux](docs/decrypt.md). Kho Git không chứa tệp thực thi.

</details>

<details>
<summary><strong>Khôi phục trên máy mới và nạp cơ sở dữ liệu</strong></summary>

1. **Chuẩn bị máy đích.** Cài một bộ D2F-Sync độc lập, tạo quản trị viên và nhập gói kết nối cùng khóa. Đối chiếu dấu vân tay trước khi ghim khóa công khai của máy nguồn. Việc nạp cơ sở dữ liệu hoặc tạo volume yêu cầu bản sao có chữ ký tin cậy.
2. **Khai báo kết nối.** Vào **Quản trị → Profile database**, tạo riêng hồ sơ nguồn và đích. Cấp quyền đọc và xuất dữ liệu cho nguồn. Tài khoản đích PostgreSQL hoặc MariaDB cần quyền tạo cơ sở dữ liệu mới và nạp bản xuất. Kiểm tra worker kết nối được tới máy và cổng đã khai báo.
3. **Kiểm tra phiên bản.** Với PostgreSQL, phiên bản chính của máy nguồn phải khớp với `pg_dump` trong image. Môi trường thử cục bộ từng dùng PostgreSQL 18 và MariaDB 11.
4. **Xem trước.** Trong **Khôi phục**, quét kho, chọn phiên, thư mục mới và hồ sơ đích. Đọc kế hoạch trước khi xác nhận.

<p align="center">
  <img src="docs/images/khoi-phuc.png" width="450" alt="Kế hoạch khôi phục sang thư mục mới sau khi xác minh chữ ký">
</p>

| Dữ liệu | Kết quả cần kiểm tra |
| --- | --- |
| PostgreSQL và MariaDB | SQL được nạp vào cơ sở dữ liệu mới tên `rbv2_<id>`. Kiểm tra dữ liệu, quyền SQL và cấu hình kết nối của ứng dụng. |
| Redis | D2F-Sync nạp RDB trong tiến trình cô lập, kiểm tra rồi dừng tiến trình. Tệp RDB nằm trong thư mục xuất. |
| Tệp và thư mục | Dữ liệu được xuất vào `RESTORE_ROOT`. Chỉ dùng merge hoặc replace với thư mục do V2 quản lý. Giữ thư mục rollback cho đến khi nghiệm thu xong. |

**Dung lượng tạm.** Worker dùng tmpfs cho bản xuất trung gian và gói đã giải mã. Đặt `WORKER_TMP_SIZE` đủ cho tệp lớn nhất và `WORKER_MEMORY` lớn hơn phần tmpfs cộng bộ nhớ đang dùng. Mặc định lần lượt là 512 MiB và 2 GiB. Chừa dung lượng đĩa cho tệp tải về, dữ liệu giải nén và bản diễn tập.

</details>

<details>
<summary><strong>Docker volume và diễn tập ứng dụng</strong></summary>

Bật Controller khi cần dừng container trong lúc đóng gói hoặc tạo volume đích mới. Trong **Quản trị → Quyền dừng container**, chọn container, nhập mật khẩu quản trị và bấm **Cấp quyền dừng** hoặc **Thu hồi quyền dừng**. Sau đó chọn nguồn loại **Container** và bật **Dừng container đã chọn khi đóng gói** trong tác vụ.

Controller lưu quyết định theo ID đầy đủ trong `runtime/control/web-permissions.json`. Container được tạo lại có ID mới và cần xét quyền lại. Quyết định trên WebUI được ưu tiên so với nhãn `backup.v2.allow-stop=true`. Nếu có `runtime/control/approved.json`, ID phải nằm trong danh sách này. Khi thu hồi quyền giữa phiên, Controller vẫn khởi động lại container mà phiên đã dừng.

```bash
sudo docker compose -f compose.yaml -f compose.controller.yaml up -d --pull never
```

Ở bước xem trước khôi phục, nhập ID artifact cần sao chép sang volume mới. Kết quả của phiên trả về tên volume. Đối với bind mount, dùng thư mục xuất trong RESTORE_ROOT làm dữ liệu để duyệt. Việc thay volume/bind của workload thật do quản trị viên thực hiện.

Khi có cấu hình Compose đã khôi phục, đọc `compose.review.json`, kiểm tra image và từng đường dẫn trong `compose.recovery.json`. Ghim image bằng digest đã xác minh và tải image đó vào Docker. Công cụ diễn tập chạy với Python 3 trên host. Ví dụ dưới đây áp dụng cho service Redis có tên `redis`.

```bash
sudo python3 rehearse.py start /var/lib/rclone-restore-v2/ban-thu --tcp redis=6379
sudo python3 rehearse.py stop /var/lib/rclone-restore-v2/rbv2-rehearsal-ID_DA_IN
```

Mỗi service cần healthcheck của image hoặc `--tcp SERVICE=PORT`. Có thể truyền `--env-json /duong/dan/secret.json` chứa ánh xạ tên biến sang chuỗi, quyền 0600. Công cụ tạo bản sao dữ liệu trong project riêng, đợi healthcheck và kiểm tra TCP được chọn. Lỗi khởi động sẽ gỡ container/mạng diễn tập. Thư mục dữ liệu được giữ để đối chiếu. TCP kiểm tra khả năng nhận kết nối. Nên kiểm tra thêm một truy vấn nghiệp vụ trước khi chuyển lưu lượng.

</details>

## Vận hành và bảo trì

<details>
<summary><strong>Chính sách giữ bản và bảo trì kho</strong></summary>

**Quản trị → Chính sách giữ bản** hiển thị danh sách dự kiến trước khi áp dụng. Chỉ áp dụng sau khi đã khôi phục thử thành công bản không có mục loại trừ tại chính đích đó. Nếu bản mới nhất có mục loại trừ, giữ bản và purge cách ly bị khóa. Bản bị loại được đưa vào `.quarantine/<run>` cạnh `runs`. Mở **Kho cách ly** để kiểm tra chữ ký và đưa bản về vị trí cũ.

Trên thẻ tác vụ, chọn **Bảo trì kho** để đặt chu kỳ, số giờ giữ bản dở và số ngày giữ bản cách ly. Giá trị 0 tắt tùy chọn tương ứng. **Chỉ xác minh ngay** đọc lại archive ở local và remote, kiểm tra chữ ký và SHA-256. Xem kết quả từng đích trong **Lịch sử → Chi tiết**. Khi bật lịch và TTL, worker chỉ dọn đường dẫn có biên nhận V2 thuộc tác vụ. Kho cách ly cần một bản còn lại tại cùng đích đã phục hồi thử và vượt kiểm tra hiện tại.

Lỗi xác minh chặn dọn tại đích lỗi. Lần xác minh cloud cần tải archive về và dùng dung lượng tạm.

Mở **Quản trị → Sức khỏe hệ thống** để kiểm tra dung lượng trước khi xác minh kho.

<p align="center">
  <img src="docs/images/suc-khoe.png" width="670" alt="Trạng thái danh mục Docker, dung lượng còn trống và công cụ đã cài">
</p>

</details>

<details>
<summary><strong>Chuyển một dịch vụ Compose đang chạy</strong></summary>

Chạy trên Docker host quản lý workload bằng cùng tài khoản và thư mục trạng thái cho cả giao dịch. Service cần đúng một container healthy, nhãn `backup.v2.allow-cutover=true`, healthcheck phản ánh khả năng phục vụ và cổng host cố định nếu có publish. Trước khi chuyển, dừng ghi ở tầng ứng dụng và xác nhận thời điểm dữ liệu phục hồi. Bản cũ và bản mới có thể phát sinh dữ liệu khác nhau sau khi mở ghi.

Chạy lệnh chuyển trên máy chủ quản lý dịch vụ. Thay tên dự án, tên dịch vụ, tệp Compose và đường dẫn trong ví dụ bằng giá trị thực.

```bash
sudo python3 cutover.py switch --project myapp --service db -f /srv/myapp/compose.yaml \
  --restore /var/lib/rclone-restore-v2/ban-thu --bind /var/lib/app=data-1
```

Kiểm tra trạng thái và xác minh ứng dụng trước khi mở ghi trở lại.

```bash
sudo python3 cutover.py status --project myapp --service db
```

**Chỉ chạy lệnh sau khi cần quay lại cấu hình cũ.**

```bash
sudo python3 cutover.py rollback --project myapp --service db
```

Thay `--bind` bằng `--volume /var/lib/app=TEN_VOLUME_DA_PHUC_HOI` khi dùng volume do controller cấp. Công cụ sao chép bind từ bản xuất đã tin cậy, lưu cấu hình trước/sau, tạo lại đúng service bằng image đang dùng và chờ healthcheck.

Khi chuyển thất bại, công cụ khôi phục cấu hình và mount trước đó. Sau mất điện trong giao dịch, chạy `cutover.py recover` với cùng project và service để tiếp tục rollback.

Thư mục `--state-dir` mặc định là `~/.local/state/rclone-backup-v2`, chứa snapshot cấu hình có thể có secret và dữ liệu bind đang sử dụng. Giữ thư mục này suốt vòng đời dịch vụ. Cutover từng service có thời gian gián đoạn. Việc mở ghi và kiểm tra nghiệp vụ sau chuyển do người vận hành thực hiện.

</details>

<details>
<summary><strong>Sao lưu SQLite và xử lý phiên gián đoạn</strong></summary>

**Sao lưu SQLite** dùng SQLite backup API và kiểm tra integrity trước khi trả tên tệp trong `runtime/web`. Bản này có dữ liệu quản trị và phiên đăng nhập, cần bảo vệ như dữ liệu nhạy cảm. Để lưu đầy đủ trạng thái của stack, giữ riêng một bản sao được bảo vệ của `runtime`, `.env` và các secret host. Khi cần bản nhất quán xuyên SQLite, vault và journal, đợi hàng đợi rỗng, dừng stack rồi sao lưu các thư mục trước khi bật lại. Bundle trong WebUI chứa remote và khóa archive. Public key ký, profile DB và SQLite có quy trình lưu riêng.

Nếu worker bị dừng trong lúc thay đổi đích, phiên có thể chuyển thành `recovery_required` và giữ khóa tài nguyên. Kiểm tra journal, container, volume và database đang tồn tại. Sau khi đối soát, quản trị viên có thể gửi `POST /api/v2/runs/<id>/reconcile` cùng mật khẩu, CSRF và `acknowledged: true`. Phiên này được ghi nhận là gián đoạn.

</details>

<details>
<summary><strong>Chuyển dữ liệu từ V1 sang V2</strong></summary>

Để nhập V1, dùng bản sao thư mục V1 có `state.json` và `rclone.conf`, gắn chỉ đọc vào `/v1` của container migration. Chạy trên bộ runtime V2 trống, trước khi lập tài khoản. Thay đường dẫn trong ví dụ bằng thư mục bản sao thực tế.

```bash
sudo docker compose stop web worker
sudo docker compose run --rm --no-deps -v "$PWD/runtime/web:/data" -v /srv/v1-copy:/v1:ro worker python3 migrate.py
sudo docker compose run --rm --no-deps -v "$PWD/runtime/web:/data" -v /srv/v1-copy:/v1:ro worker python3 migrate.py --apply
sudo docker compose up -d
```

Kiểm tra lại nguồn và quyền quản trị trước khi bật các lịch đã nhập. Có thể quay lại stack V1 ban đầu với thư mục dữ liệu riêng của V1.

</details>

## Kiểm thử và phát triển

<details>
<summary><strong>Chạy bộ kiểm thử trên máy Linux có Docker Engine</strong></summary>

Từ thư mục gốc của dự án, chạy các lệnh sau trong môi trường thử riêng. Bộ kiểm thử tạo dự án Compose và volume riêng, đồng thời cần tải image cơ sở dữ liệu ở lần chạy đầu.

```bash
bash tests/local.sh
python3 tests/rehearsal.py
```

| Tệp | Phạm vi kiểm tra |
| --- | --- |
| [tests/filesystem.py](tests/filesystem.py) | Chính sách filesystem, socket/symlink/FIFO, race, archive, manifest, restore, retention. |
| [tests/e2e.py](tests/e2e.py) | Đăng nhập, CSRF, quyền, lịch, sao lưu, xác minh, khôi phục tệp và Compose, chính sách giữ bản. |
| [tests/recovery.py](tests/recovery.py) | Khôi phục giữa hai môi trường độc lập và ba hệ cơ sở dữ liệu qua API. |
| [tests/restart.py](tests/restart.py) | Khởi động lại worker và kiểm tra khóa tài nguyên sau gián đoạn. |
| [tests/browser.mjs](tests/browser.mjs) | Kiểm tra giao diện bằng Playwright với `TEST_URL` và `SETUP_TOKEN` của môi trường thử mới. |

</details>

## Giấy phép

D2F-Sync được phát hành theo [GNU AGPL phiên bản 3](LICENSE) (`AGPL-3.0-only`). Bạn có thể sử dụng, sửa đổi và phân phối phần mềm theo giấy phép này. Nếu bạn sửa đổi chương trình, người dùng tương tác với phiên bản đó qua mạng phải có cách tải miễn phí mã nguồn tương ứng theo [Điều 13](LICENSE#L540).

Các thành phần đi kèm có [giấy phép riêng](THIRD_PARTY_NOTICES.md).

---

[Trang chủ TDev Team](https://tdev.ovh) · [Báo lỗi](https://github.com/tdev8x/D2F-Sync/issues) · [Tải xuống](https://github.com/tdev8x/D2F-Sync/releases)

<sub>© 2026 TDev Team · Docker to Filen Sync. Vui lòng giữ dòng ghi công TDev Team khi chia sẻ hoặc chỉnh sửa phần mềm.</sub>
