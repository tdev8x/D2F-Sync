# Đóng gói D2F Decrypt

Đây là thao tác của người quản trị khi phát hành phiên bản mới. Người sử dụng chỉ cần vào **Khôi phục → Giải mã ngoại tuyến** và tải chương trình phù hợp với máy dùng để mở bản sao.

## Windows x64

Dùng máy dựng Windows x64 với Python 3.12 có Tcl/Tk. Để dựng đúng phiên bản, tải **Source code (zip)** tại [D2F Decrypt v1.0.0](https://github.com/tdev8x/D2F-Sync/releases/tag/decrypt-v1.0.0), giải nén và mở PowerShell ở thư mục chứa README.md. Có thể đọc [mã ứng dụng](../app/d2f_decrypt.py) và [tập lệnh đóng gói](../tools/build-decrypt.ps1) trước khi chạy.

```powershell
.\tools\build-decrypt.ps1
```

Nếu máy không có trình khởi chạy `py`, truyền đường dẫn Python 3.12 x64 bằng `-PythonExe`. Tập lệnh tạo môi trường riêng trong `.test`, tải PyInstaller 6.22.3 và cryptography 51.0.1, tạo `dist\D2F-Decrypt.exe`, đối chiếu mã ứng dụng nhúng với mã nguồn rồi in SHA-256. Phép đối chiếu này chỉ kiểm tra phần mã ứng dụng chính. Phiên bản Python, thư viện phụ và môi trường dựng có thể làm mã băm của tệp tự dựng khác bản phát hành.

Để kiểm tra tệp tải về từ GitHub, chạy `Get-FileHash .\D2F-Decrypt.exe -Algorithm SHA256` trong thư mục tải về và đối chiếu với dòng cùng tên trong `SHA256SUMS`. Bản v1.0.0 chưa ký số Windows.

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
