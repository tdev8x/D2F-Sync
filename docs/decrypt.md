# Đóng gói D2F Decrypt

Đây là thao tác của người quản trị khi phát hành phiên bản mới. Người sử dụng chỉ cần vào **Khôi phục → Giải mã ngoại tuyến** và tải chương trình phù hợp với máy dùng để mở bản sao.

## Windows x64

Dùng máy dựng Windows x64 với Python 3.12 có Tcl/Tk. Chạy PowerShell tại thư mục dự án. Các bước dưới đây tạo tệp độc lập, không có cửa sổ dòng lệnh.

```powershell
py -3.12 -m venv .test\decrypt
.test\decrypt\Scripts\python.exe -m pip install pyinstaller==6.22.3 cryptography==51.0.1
.test\decrypt\Scripts\python.exe -m PyInstaller --onefile --windowed --name D2F-Decrypt --specpath .test --workpath .test\build --distpath dist app\d2f_decrypt.py
Get-FileHash dist\D2F-Decrypt.exe
```

## Linux desktop x64 và ARM64

Chọn `amd64` hoặc `arm64`. Cần Docker có thể chạy kiến trúc đích. Tạo tệp nén để giữ quyền thực thi khi tải qua trình duyệt. Thử trên Linux có giao diện X11 hoặc XWayland và thư viện hệ thống tương thích Debian 12. Nút mở thư mục sử dụng `xdg-open`.

```bash
arch=amd64
mkdir -p dist
docker run --rm --platform "linux/$arch" -e ARCH="$arch" \
  -v "$PWD/app:/src:ro" -v "$PWD/dist:/out" python:3.12-slim-bookworm sh -ec '
  apt-get update -qq
  apt-get install -y --no-install-recommends binutils tk8.6
  python -c "import tkinter"
  pip install --only-binary=:all: pyinstaller==6.22.3 cryptography==51.0.1
  cd /tmp
  pyinstaller --onefile --name D2F-Decrypt /src/d2f_decrypt.py
  tar -czf "/out/D2F-Decrypt-linux-$ARCH.tar.gz" -C dist D2F-Decrypt
'
sha256sum "dist/D2F-Decrypt-linux-$arch.tar.gz"
```

## Đưa lên WebUI

1. Kiểm tra từng bản bằng dữ liệu thử, ngắt kết nối mạng và thử cả mật khẩu sai lẫn đúng. Thử thêm một tệp cũ với gói khóa xuất từ máy thử. Kiểm tra kết quả và xác nhận công cụ từ chối ghi đè.
2. Chuyển các tệp đã kiểm tra sang máy chủ qua kênh tin cậy. Đối chiếu SHA-256 với bản dựng trước khi cài. Giữ nguyên tên `D2F-Decrypt.exe`, `D2F-Decrypt-linux-amd64.tar.gz` và `D2F-Decrypt-linux-arm64.tar.gz`. Đặt chúng trong `runtime/downloads/` tại thư mục dự án. Chỉ cấp quyền ghi cho người quản trị. Không lưu khóa hoặc bản sao tại đây.
3. Khi nâng cấp từ phiên bản chưa gắn thư mục này, cập nhật mã và image rồi tạo lại riêng dịch vụ web bằng `docker compose up -d --no-deps web`. Những lần bổ sung tệp sau chỉ cần mở lại menu Khôi phục. Chỉ người đã đăng nhập tải được các bản chạy sẵn.
4. Kiểm tra tải từ trình duyệt và so sánh SHA-256. Nếu bản dựng chưa ký số, có thể xuất hiện cảnh báo của hệ điều hành. Xác minh nguồn và mã băm trước khi chạy.
