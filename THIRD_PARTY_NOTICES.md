# Thông báo bản quyền của bên thứ ba

[Giấy phép D2F-Sync](LICENSE) áp dụng cho mã của dự án. Các thành phần dưới đây do tác giả tương ứng phát hành theo điều khoản riêng.

## Rclone

Image chính dùng chương trình Rclone từ `rclone/rclone:1.76.0`. Mã nguồn và giấy phép MIT của bản này có trong [Rclone v1.76.0](https://github.com/rclone/rclone/tree/v1.76.0) và [COPYING](https://github.com/rclone/rclone/blob/v1.76.0/COPYING).

```text
Copyright (C) 2012 by Nick Craig-Wood http://www.craig-wood.com/nick/

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## Gateway Filen WebDAV

Gateway tùy chọn sử dụng hai thư viện do Filen phát hành theo GNU Affero General Public License phiên bản 3.

- [@filen/sdk](https://www.npmjs.com/package/@filen/sdk) cung cấp chức năng đăng nhập và truy cập tài khoản Filen.
- [@filen/webdav](https://www.npmjs.com/package/@filen/webdav) cung cấp máy chủ WebDAV.

Tệp [gateway/package.json](gateway/package.json) chọn thẻ `latest`. Phiên bản thực tế phụ thuộc vào thời điểm dựng image. Có thể đọc [toàn văn GNU AGPL phiên bản 3](LICENSE) trong kho này.

## Thành phần môi trường chạy

Image chính dựa trên Alpine Linux và cài các gói Python, cryptography, PyYAML, 7zip, chứng chỉ CA, dữ liệu múi giờ, công cụ khách PostgreSQL, MariaDB và Redis. Image gateway dùng Node.js trên Alpine Linux. Danh sách gói và phiên bản phụ thuộc vào bản dựng. Xem [giấy phép 7-Zip](https://www.7-zip.org/license.txt) và [mã nguồn 7-Zip](https://www.7-zip.org/download.html).

Để kiểm tra các gói trong một bản phát hành, dùng `apk info -v` và `apk info --license TÊN_GÓI` trong container tương ứng. Trong gateway, dùng `npm ls --all` tại `/app` để xác định cây phụ thuộc. Khi phân phối lại image, hãy giữ các thông báo bản quyền và cung cấp giấy phép, mã nguồn tương ứng theo yêu cầu của từng thành phần.

- [Danh mục gói Alpine Linux](https://pkgs.alpinelinux.org/)
- [Giấy phép và thông báo đi kèm Node.js](https://github.com/nodejs/node/blob/v22.x/LICENSE)
