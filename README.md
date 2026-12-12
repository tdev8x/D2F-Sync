# D2F-Sync

[![Giấy phép GNU AGPL v3](https://img.shields.io/badge/License-AGPL--3.0--only-blue.svg)](LICENSE)

**Docker to Filen Sync - TDev Team**

Sao lưu và khôi phục dữ liệu Docker trên Ubuntu qua WebUI tiếng Việt. Hỗ trợ Filen, S3, WebDAV, SFTP, Local và Crypt qua Rclone.

**Giải mã ngoại tuyến** · [Tải D2F Decrypt cho Windows và Linux](https://github.com/tdev8x/D2F-Sync/releases/tag/decrypt-v1.0.0) · [Mã nguồn](app/d2f_decrypt.py) · [Tự tạo tệp .exe](docs/decrypt.md#windows-x64)

<p align="center">
  <img src="docs/images/tong-quan.png" width="960" alt="Tổng quan các tác vụ, lịch chạy và kết quả sao lưu trong bảy ngày với dữ liệu mẫu">
</p>

*Giao diện quản lý tác vụ với dữ liệu minh họa.*

<details>
<summary><strong>Mở bản sao bằng 7-Zip và giải mã ngoại tuyến</strong></summary>

Trong **Tác vụ → Nơi lưu → Định dạng bản sao**, chọn **7-Zip · .7z có mật khẩu**. Tạo mật khẩu 14–96 ký tự hoặc chọn mật khẩu đã lưu. Các lần sao lưu tiếp theo tạo từng tệp `.7z` với tên bên trong được mã hóa. Mở bằng 7-Zip, nhập mật khẩu và mở tiếp `data.tar.gz` để lấy dữ liệu. Mỗi gói cần một thư mục giải nén riêng. Để duy trì quyền tệp và metadata Linux, dùng chức năng khôi phục của D2F-Sync. Xuất lại gói kết nối và khóa sau khi tạo mật khẩu.

**Khôi phục → Quét kho** hiển thị tên tác vụ, ngày giờ, máy nguồn, kho, dung lượng, số gói và kiểu mã hóa. Đường dẫn thật vẫn có trong **Thông tin kỹ thuật**.

Với `.tar.gz.enc`, vào **Khôi phục → Giải mã ngoại tuyến**, chọn bản dành cho máy dùng để mở tệp. Trên Windows x64, nhấp đúp **D2F-Decrypt.exe**. Trên Linux desktop x64 hoặc ARM64, giải nén gói tải về rồi mở **D2F-Decrypt**. Các bản chạy sẵn có giao diện tiếng Việt và không cần cài Python.

1. Đặt `manifest.json` cùng thư mục với các tệp `.tar.gz.enc` của cùng một phiên. Bấm **Chọn tệp**.
2. Nhập mật khẩu tạo khóa nếu công cụ nhận dạng được khóa `pp2-`. Nếu được yêu cầu dùng gói khóa, chọn `rclone-v2-keys.txt` và nhập mật khẩu đã đặt khi xuất gói.
3. Bấm **Giải mã → Mở thư mục**. Tệp `.tar.gz` nằm trong thư mục `Da-giai-ma` cạnh bản sao, trừ khi bạn chọn nơi lưu khác. Hãy bảo vệ tệp đã giải mã và lưu gói khóa ở nơi riêng.

**Dành cho quản trị viên** · WebUI hiển thị những bản chạy sẵn có trong `runtime/downloads/` hoặc thư mục đặt bằng `D2F_DOWNLOADS_DIR`. Chỉ đặt các tệp từ bản dựng tin cậy tại đây. Thư mục được gắn chỉ đọc vào dịch vụ web. Mã nguồn Git không chứa các tệp thực thi. [Hướng dẫn đóng gói](docs/decrypt.md).

Trên máy chủ không có giao diện, có thể dùng [mã nguồn](app/d2f_decrypt.py) với Python 3 và thư viện `cryptography`.

```bash
python3 d2f_decrypt.py --bundle rclone-v2-keys.txt -o ket-qua data-1.tar.gz.enc
tar -tzf ket-qua/data-1.tar.gz
```

Gói khóa được xuất ở **Quản trị → Xuất kết nối và khóa**. Dùng mật khẩu mở gói và gói chứa đúng khóa lưu trữ hoặc khóa riêng X25519. Riêng khóa `pp2-`, có thể thay `--bundle rclone-v2-keys.txt` bằng `--manifest manifest.json` và nhập mật khẩu tạo khóa. Khóa `pp-` đời trước cần gói khôi phục. Công cụ kiểm tra xác thực AES-GCM trước khi xuất tệp, giữ nguyên bản mã và từ chối ghi đè.

</details>

## Cài từ GitHub

Trên máy Ubuntu đã có Docker Engine và Docker Compose v2, kiểm tra các đường dẫn nguồn và đích ở phần cài đặt trước khi chạy trình cài.

```bash
git clone https://github.com/tdev8x/D2F-Sync.git
cd D2F-Sync
sudo bash install.sh
```

Mở mục **Hướng dẫn** trong WebUI để tra cứu các bước kết nối, sao lưu và phục hồi.

Bộ cài chạy WebUI tiếng Việt, worker sao lưu, danh mục Docker và gateway đọc danh mục. WebUI lắng nghe trên loopback cổng 8788. Bản phát hành thử dùng image `local/rclone-backup:2-dev`.

## Hướng dẫn sử dụng

<details>
<summary><strong>Cài đặt và đăng nhập lần đầu</strong></summary>

Cần Docker Engine và Docker Compose v2 có `up --wait`. Giải nén bộ cài vào thư mục riêng ngoài vùng sao lưu. Khi dùng bộ cài offline, lưu image nén đúng kiến trúc cùng thư mục với `install.sh`. Cài từ mã nguồn sẽ cần mạng để build image.

Ví dụ giải nén bộ cài ARM64 từ thư mục chứa gói phát hành và SHA256SUMS. Thay `arm64` bằng `amd64` trên máy x86-64. Gói Ubuntu đã chứa cả image nén.

```bash
sha256sum --ignore-missing -c SHA256SUMS
mkdir -m 700 rclone-v2
tar -xzf rclone-backup-v2-ubuntu-arm64.tar.gz -C rclone-v2
cd rclone-v2
```

```bash
sudo bash install.sh
sudo docker compose ps
curl -fsS http://127.0.0.1:8788/health/ready
sudo cat runtime/web/setup-token
```

Từ máy cá nhân, mở SSH tunnel bằng `ssh -L 8788:127.0.0.1:8788 user@may-ubuntu` rồi truy cập `http://127.0.0.1:8788`. Lần đầu, nhập mã thiết lập và tự chọn tên quản trị cùng mật khẩu từ 12 ký tự. Mã có hạn 24 giờ và được tiêu thụ sau khi tạo tài khoản. Nếu chưa có tài khoản và mã đã hết hạn, dừng web, di chuyển tệp token cũ sang vị trí riêng rồi khởi động web để cấp lại. Bản cài mới không cấp sẵn user hoặc mật khẩu.

<p align="center">
  <img src="docs/images/dang-nhap.png" width="760" alt="Màn hình đăng nhập D2F-Sync">
</p>

Trình cài tạo `.env` nếu tệp chưa có. `SOURCE_ROOT` mặc định là `/srv`, `VOLUME_ROOT` lấy từ DockerRootDir, `BACKUP_ROOT` là `/var/backups/rclone-v2` và `RESTORE_ROOT` là `/var/lib/rclone-restore-v2`. Chọn các đường dẫn tuyệt đối riêng biệt. Tạo sẵn thư mục nguồn. Sau khi sửa `.env` chạy lại trình cài. Hỗ trợ volume driver local và bind nằm trong SOURCE_ROOT. Các mount từ plugin, Docker rootless và filesystem mạng cần kiểm thử riêng. **Quan trọng:** `BACKUP_ROOT` và `RESTORE_ROOT` phải thuộc `root` (worker chạy root nhưng `cap_drop: ALL` nên thiếu `CAP_DAC_OVERRIDE`, không ghi được vào thư mục của user thường). `install.sh` tự `chown root:root` hai thư mục này kể cả khi chúng đã tồn tại; không đổi chủ sang user thường, nếu không backup/restore sẽ báo `PermissionError`. Nếu gặp lỗi này, chạy lại `sudo bash install.sh` hoặc `sudo chown root:root <BACKUP_ROOT> <RESTORE_ROOT>`.

</details>

<details>
<summary><strong>Chọn nguồn Docker và cấp quyền cho thư mục dự án</strong></summary>

Trong **Tác vụ → Tạo tác vụ → Nguồn**, tìm theo tên hoặc đường dẫn và đánh dấu nhiều mục. **Đo dung lượng** cộng kích thước tệp trước khi nén, dừng sau khoảng 2 giây hoặc 50.000 mục. Dấu ≥ cho biết phép đo chưa hoàn tất.

- **Volumes** hiển thị dữ liệu local có thư mục `_data` và tên container đang sử dụng. Chọn volume độc lập nếu container còn gắn Docker socket.
- **Container** thu tất cả mount hỗ trợ. Dòng bị khóa hiển thị lý do. Sau khi tạo lại container, hãy kiểm tra ID và chọn lại.
- **Thư mục** cho phép chọn cả gốc hoặc mở từng cấp. Các thư mục ẩn vẫn nằm trong bản sao cả cây. Mã hóa bản sao nếu có tệp cấu hình hoặc khóa. Liên kết tượng trưng và tệp đặc biệt sẽ làm phiên sao lưu bị từ chối.
- **Database** liệt kê profile nguồn đã cấu hình trong **Quản trị → Profile database**. Cảnh báo dựa trên tên image và trạng thái container, có thể bỏ sót image tùy chỉnh. Dùng dump cho cơ sở dữ liệu đang chạy.

Ở **Nơi lưu**, dùng **Duyệt nơi lưu** hoặc **Duyệt cloud** để chọn đích. **Tạo và chọn** tạo thư mục ngay. Một số dịch vụ cloud chỉ hiện thư mục sau khi có tệp.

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
<summary><strong>Tạo bản sao lưu đầu tiên và đặt lịch</strong></summary>

1. Mở **Kết nối → Thêm kết nối**. WebUI cung cấp Filen, S3, WebDAV, SFTP, Local và Crypt. Với Filen, điền email, mật khẩu và API key của tài khoản. Dùng **Kiểm tra quyền** trong một thư mục thử riêng. Các thao tác ghi và xóa chỉ diễn ra khi được chọn. [Tài liệu Filen của Rclone](https://rclone.org/filen/)
2. Trong **Quản trị**, tạo khóa archive nếu cần mã hóa dữ liệu cả trên máy chủ. Xuất gói kết nối và khóa với mật khẩu riêng từ 14 ký tự, lưu gói ngoài host. Sau bản sao đầu tiên, lưu public key và fingerprint từ **Khóa ký máy này** qua một kênh tin cậy. **Xoay khóa archive** tạo một khóa AES-256-GCM mới cho các bản sao **về sau** trong khi vẫn giữ khóa cũ để giải mã các bản cũ (không cần mã hóa lại). **Ngừng khóa archive** gỡ một khóa khỏi vault (chặn nếu còn tác vụ đang dùng hoặc là khóa cuối); bản đã mã hóa bằng khóa bị ngừng sẽ không giải mã được, nên chỉ ngừng sau khi đã xuất gói khôi phục và xác nhận không còn cần. Mã hóa nội dung tệp (`.tar.gz.enc`) dùng đúng khóa archive chọn trong tác vụ; đây là mã hóa tệp, tách biệt với mã hóa đường truyền của rclone/Filen. Ngoài khóa đối xứng trong vault, V2 hỗ trợ hai kiểu mã hóa nội dung khác: **khóa công khai (X25519)** — tạo ở *Quản trị → Tạo khóa công khai*, chọn trong tác vụ ở ô "Mã hóa bằng khóa công khai"; archive/manifest được mã hóa tới khóa công khai, khóa riêng nằm trong vault và **bộ khôi phục**, nên máy mới chỉ cần nhập gói khôi phục là giải mã được (mạnh nhất cho disaster recovery); và **khóa tạo từ mật khẩu** (*Quản trị → Tạo khóa từ mật khẩu*) — suy ra khóa 256-bit bằng scrypt, lưu trong vault kèm bộ khôi phục để lịch chạy tự động vẫn dùng được. Danh sách khóa công khai xem ở *Quản trị → Khóa công khai*.
3. Chọn **Tác vụ → Tạo tác vụ**. Chọn thư mục, container, volume hoặc profile DB, thư mục local, remote và thư mục cloud. Chọn khóa archive cho tác vụ. Đặt múi giờ IANA và xem ba lần chạy kế tiếp trước khi bật lịch. Chọn **Chạy ngay** rồi xem **Lịch sử → Chi tiết**.
4. Thêm tệp Compose tương đối trong SOURCE_ROOT nếu cần cấu hình ứng dụng để diễn tập. Chọn cả container có mount dữ liệu để ánh xạ service vào archive. Những nguồn đang được ứng dụng ghi cần dump nhất quán hoặc dừng dịch vụ đã duyệt.

<p align="center">
  <img src="docs/images/lich-chay.png" width="480" alt="Cấu hình tác vụ chạy hằng ngày lúc 02 giờ 30 theo giờ Việt Nam">
</p>

Mỗi bản nằm ở `<thư mục>/rclone-backup/v2/<host>/jobs/<job>/runs/<run>`. `<host>`, `<job>`, `<run>` là **định danh dạng hex**, không phải mã băm hay mã hóa, và **không cho biết đã backup container nào**. Danh tính nguồn (tên container, service, image, image_digest, mount) nằm trong `manifest.json` của thư mục run: xem **Lịch sử → Chi tiết** trong WebUI hoặc đọc `manifest.json`. Khi tác vụ chọn khóa archive, mỗi archive có đuôi `.tar.gz.enc` — đây là **mã hóa nội dung (AES-256-GCM) ngay trên tệp**, không chỉ là mã hóa đường truyền; `manifest.json` cũng được ký Ed25519 và gói bằng khóa. Worker lưu archive trước, kiểm dữ liệu, công bố manifest và cuối cùng là COMPLETE. Khi có cloud, worker đọc lại nội dung bằng Rclone. Local backend của WebUI dùng vùng con `.remote-test/<tên remote>` trong BACKUP_ROOT. `manifest.json` (và `latest.json` cạnh `runs`) có thêm `job_name`, `local_folder`, `cloud_folder` để mở thư mục là biết ngay backup thuộc tác vụ nào và thư mục đích nào, không cần tra ngược.

</details>

<details>
<summary><strong>Cơ sở dữ liệu và khôi phục trên máy mới</strong></summary>

- Trong **Quản trị → Profile database**, tạo riêng profile nguồn và profile đích phục hồi. Cấp quyền đọc/dump ở nguồn. Tài khoản đích PostgreSQL hoặc MariaDB cần đủ quyền tạo database mới và nạp dump trên server diễn tập. Worker phải truy cập được host và port của profile. PostgreSQL yêu cầu major của nguồn khớp với pg_dump trong image. Lần thử local dùng PostgreSQL 18 và MariaDB 11.
- Cài stack độc lập, tạo quản trị mới, nhập bộ khóa/remote, ghim public key máy nguồn sau khi đối chiếu fingerprint. Tạo lại profile DB đích. Mở **Khôi phục**, chọn thư mục kho cần quét, mở **Xem trước**, chọn thư mục mới và profile đích. Bản đã ký bằng khóa tin cậy là điều kiện để nạp database hoặc tạo volume.
- SQL được nạp vào database mới có tên `rbv2_<id>`. Redis nạp RDB vào tiến trình cô lập, kiểm tra rồi dừng và giữ RDB trong thư mục xuất. Kiểm tra ứng dụng, quyền SQL và secret trước khi chuyển dịch vụ thật.
- Mặc định xuất tệp vào RESTORE_ROOT. Chế độ merge/replace chỉ áp dụng cho thư mục xuất do V2 quản lý. Worker giữ thư mục rollback khi đổi chỗ thành công. Kiểm tra kết quả và giữ thư mục cũ đến khi hoàn thành nghiệm thu.
- Mã hóa sử dụng tmpfs cho dump trung gian và archive giải mã trước khi giải nén. Đặt `WORKER_TMP_SIZE` đủ cho dump/đầu vào giải mã lớn nhất, `WORKER_MEMORY` lớn hơn tmpfs cộng bộ nhớ chạy thực tế. Mặc định tương ứng 512 MiB và 2 GiB. Trên đĩa restore cần chỗ cho tải xuống, dữ liệu đã giải nén và bản diễn tập. Kiểm tra dung lượng tại **Quản trị → Sức khỏe hệ thống**.

<p align="center">
  <img src="docs/images/khoi-phuc.png" width="450" alt="Kế hoạch khôi phục sang thư mục mới sau khi xác minh chữ ký">
</p>

</details>

<details>
<summary><strong>Docker volume và diễn tập ứng dụng</strong></summary>

Bật Controller khi cần dừng container trong lúc đóng gói hoặc tạo volume đích mới. Trong **Quản trị → Quyền dừng container**, chọn container, nhập mật khẩu quản trị và bấm **Cấp quyền dừng** hoặc **Thu hồi quyền dừng**. Sau đó chọn nguồn loại **Container** và bật **Dừng container đã chọn khi đóng gói** trong tác vụ. Controller lưu quyết định theo ID đầy đủ trong `runtime/control/web-permissions.json`. Container được tạo lại có ID mới và cần xét quyền lại. Quyết định trên WebUI được ưu tiên so với nhãn `backup.v2.allow-stop=true`. Nếu có `runtime/control/approved.json`, ID phải nằm trong danh sách này. Khi thu hồi quyền giữa phiên, Controller vẫn khởi động lại container mà phiên đã dừng.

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

<details>
<summary><strong>Chính sách giữ bản và bảo trì kho</strong></summary>

**Quản trị → Chính sách giữ bản** hiển thị danh sách dự kiến trước khi áp dụng. Cần có lần khôi phục đã xác minh ở chính đích đó. Bản bị loại được đưa vào `.quarantine/<run>` cạnh `runs`. Mở **Kho cách ly** để kiểm tra chữ ký và đưa bản về vị trí cũ.

Trên thẻ tác vụ, chọn **Bảo trì kho** để đặt chu kỳ, số giờ giữ bản dở và số ngày giữ bản cách ly. Giá trị 0 tắt tùy chọn tương ứng. **Chỉ xác minh ngay** đọc lại archive ở local và remote, kiểm tra chữ ký và SHA-256. Xem kết quả từng đích trong **Lịch sử → Chi tiết**. Khi bật lịch và TTL, worker chỉ dọn đường dẫn có biên nhận V2 thuộc tác vụ. Kho cách ly cần một bản còn lại tại cùng đích đã phục hồi thử và vượt kiểm tra hiện tại. Lỗi xác minh chặn dọn tại đích lỗi. Lần xác minh cloud cần tải archive về và dùng dung lượng tạm.

Mở **Quản trị → Sức khỏe hệ thống** để kiểm tra dung lượng trước khi xác minh kho.

<p align="center">
  <img src="docs/images/suc-khoe.png" width="670" alt="Trạng thái danh mục Docker, dung lượng còn trống và công cụ đã cài">
</p>

</details>

<details>
<summary><strong>Chuyển một dịch vụ Compose đang chạy</strong></summary>

Chạy trên Docker host quản lý workload bằng cùng tài khoản và thư mục trạng thái cho cả giao dịch. Service cần đúng một container healthy, nhãn `backup.v2.allow-cutover=true`, healthcheck phản ánh khả năng phục vụ và cổng host cố định nếu có publish. Trước khi chuyển, dừng ghi ở tầng ứng dụng và xác nhận thời điểm dữ liệu phục hồi. Bản cũ và bản mới có thể phát sinh dữ liệu khác nhau sau khi mở ghi.

```bash
sudo python3 cutover.py switch --project myapp --service db -f /srv/myapp/compose.yaml \
  --restore /var/lib/rclone-restore-v2/ban-thu --bind /var/lib/app=data-1
sudo python3 cutover.py status --project myapp --service db
sudo python3 cutover.py rollback --project myapp --service db
```

Thay `--bind` bằng `--volume /var/lib/app=TEN_VOLUME_DA_PHUC_HOI` khi dùng volume do controller cấp. Công cụ sao chép bind từ bản xuất đã tin cậy, lưu cấu hình trước/sau, tạo lại đúng service bằng image đang dùng và chờ healthcheck. Khi chuyển thất bại, công cụ khôi phục cấu hình và mount trước đó. Sau mất điện trong giao dịch, chạy `cutover.py recover` với cùng project và service để tiếp tục rollback. Thư mục `--state-dir` mặc định là `~/.local/state/rclone-backup-v2`, chứa snapshot cấu hình có thể có secret và dữ liệu bind đang sử dụng. Giữ thư mục này suốt vòng đời dịch vụ. Cutover từng service có thời gian gián đoạn. Việc mở ghi và kiểm tra nghiệp vụ sau chuyển do người vận hành thực hiện.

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

<details>
<summary><strong>Kiểm thử trên máy cục bộ</strong></summary>

Từ thư mục gốc của dự án trên host có Linux Docker Engine, chạy bộ test bằng lệnh sau. Bộ test tạo các Compose project và Docker volume riêng cho fixture. Lần đầu cần tải các image database.

```bash
bash tests/local.sh
python3 tests/rehearsal.py
```

`tests/e2e.py` kiểm tra login, CSRF, quyền, lịch, sao lưu, xác minh, khôi phục file/Compose và retention. `tests/recovery.py` diễn tập hai bộ runtime độc lập và ba hệ database qua API sản phẩm. `tests/restart.py` kiểm tra khởi động lại worker và khóa sau gián đoạn. `tests/browser.mjs` dùng Playwright trên một stack thử mới, cần TEST_URL và SETUP_TOKEN của stack đó.

</details>

## Giấy phép

© 2026 TDev Team. Mã nguồn D2F-Sync do TDev Team phát hành theo [GNU Affero General Public License phiên bản 3](LICENSE) (`AGPL-3.0-only`).

Bạn có thể sử dụng, sửa đổi và phân phối phần mềm theo các điều khoản của giấy phép. Nếu bạn sửa đổi chương trình và cho phép người dùng tương tác với bản sửa đổi qua mạng, hãy cung cấp cho họ cách tải miễn phí mã nguồn tương ứng theo điều 13.

Các thành phần bên thứ ba có giấy phép riêng. Xem [thông tin bản quyền và giấy phép của các thành phần đi kèm](THIRD_PARTY_NOTICES.md).
