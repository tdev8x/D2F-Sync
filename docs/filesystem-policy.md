# Nâng cấp chính sách filesystem — D2F-Sync V2

Bản nâng cấp từ commit nguồn `50b502c928a411876f63a0a89f35c6b201007874` (ZIP được cung cấp). Không đổi schema SQLite, format_version 2, định dạng TAR/GZIP, cơ chế mã hóa, đường dẫn kho hoặc giao thức Rclone. Các manifest V1/V2 cũ không có trường mới vẫn đọc được.

## 1. Chính sách cho từng tác vụ

Trong **Tác vụ → Sửa → Chính sách filesystem**. Job cũ không có trường `filesystem` dùng mặc định sau (đây là thay đổi hành vi có chủ đích):

```json
{
  "filesystem": {
    "socket": "skip",
    "fifo": "fail",
    "symlink": "fail",
    "exclude": []
  }
}
```

| Loại mục | Mặc định | Tùy chỉnh |
|---|---|---|
| Tệp thường, thư mục | include | Có thể loại trừ đường dẫn con rõ ràng |
| Unix socket | skip, ghi cảnh báo | fail |
| FIFO / named pipe | fail | skip, ghi cảnh báo |
| Symlink (kể cả broken link) | fail | skip, ghi cảnh báo; không bao giờ dereference |
| Device / loại không biết | fail | Không cho phép bỏ qua trực tiếp |
| Đường dẫn nguồn chính | phải là tệp/thư mục | Không thể loại trừ chính nguồn |

`exclude` là danh sách **đường dẫn tương đối chính xác** trong mỗi nguồn/mount, không hỗ trợ glob. Ví dụ `["run/service.sock", "cache"]` bỏ riêng socket và cả cây `cache`. Tối đa 64 đường dẫn, mỗi đường dẫn 512 ký tự; không chấp nhận đường dẫn tuyệt đối, `..`, wildcard hoặc ký tự không hợp lệ. Cùng quy tắc áp dụng trên mọi nguồn filesystem của Job: nếu chỉ muốn loại trừ trong một mount, tách thành Job riêng. Mục loại trừ thư mục được đếm là một mục, không duyệt hoặc đếm các hậu duệ. Device ở bên trong một cây đã loại trừ không được đọc/duyệt.

**Không loại trừ dump database hoặc metadata Compose:** chúng dùng chính sách strict riêng, tất cả mục đặc biệt bị từ chối. Symlink chưa được bảo toàn dưới dạng link; hard link vẫn được chụp như tệp độc lập. Tùy chọn skip symlink/FIFO có thể làm ứng dụng không chạy được sau restore; chỉ bật khi đã xác định mục tái tạo được hoặc không cần thiết. Không xóa tệp nguồn để chữa lỗi.

## 2. Hợp đồng thống nhất Backup/Restore

- `app/file_policy.py`: phân loại, validate, quyết định include/skip/reject, thông tin lỗi, tổng hợp coverage. Walker Linux dùng `dir_fd`, `O_PATH|O_NOFOLLOW` cho từng thành phần; chỉ mở đọc qua tham chiếu FD của kernel sau khi xác minh inode/loại. Không đi theo symlink của nguồn. Kiểm tra inode, mode, kích thước, mtime/ctime trước và sau capture. Scanner là ước tính, không phải snapshot nhất quán; capture vẫn kiểm tra lại. Các tên mà Restore không thể giải nén an toàn (ví dụ chứa `:` hoặc quá 64 cấp) được báo trước thay vì tạo archive không thể restore.
- `source_paths.measure`: cùng walker và policy, trả `omissions`, `rejected`, `errors` và `partial`; số byte là kích thước tệp được chọn trước nén. Giới hạn đo khoảng 2 giây/50.000 mục; không chứng minh nội dung có thể đọc hoặc không thay đổi sau quét.
- `archive_io.capture` và `engine.publish`: chỉ archive tệp thường/thư mục; giữ metadata và kiểm tra thay đổi. Một lỗi nghiêm trọng vẫn hủy phiên và dọn staging; không tạo COMPLETE cho phiên lỗi. Lỗi có cấu trúc được ghi `detail.error`, gồm `code`, `path`, `entry_type`, `source`, `source_index`, `source_total` nếu có. Mã lỗi `UNSUPPORTED_ENTRY`, `SOURCE_CHANGED`, `SOURCE_IO`, `UNRESTORABLE_PATH`. Ví dụ `source_index=2`, `path=run/app.sock`, `entry_type=socket` là dữ liệu minh họa, không phải kết quả từ máy thật.
- Manifest V2 chứa `filesystem_policy`, `artifacts[].omissions` (count, by_type, by_reason, sample tối đa 12 mục/artifact, truncated). Mẫu đường dẫn giới hạn 512 ký tự và có cờ `path_truncated`. Manifest vẫn được mã hóa nếu Job yêu cầu và được ký Ed25519. `result.coverage` tổng hợp số mục bị loại trừ, artifact/nguồn và tối đa 24 mẫu. Log và SQLite runtime có thể chứa đường dẫn được phân quyền theo Job; chúng không được mã hóa bởi archive key. `COMPLETE` nghĩa là các artifact đã công bố/xác minh, không có nghĩa là mọi dữ liệu nguồn đều đã được chụp.
- Giữ trạng thái máy `succeeded` để không phá scheduler, `run_copies`, các client V2; UI hiển thị **Hoàn tất có cảnh báo** và alert `coverage/<job>` nếu có omission. RPO vẫn đo phiên hoàn tất, không phải bằng chứng không có omission. Bản sao có omission phải được xem xét trước khi đưa vào sử dụng.
- Restore dùng classifier nghiêm ngặt, không tái tạo symlink, hardlink entry, FIFO/device hay sparse TAR. Từ chối tên nguy hiểm, mục trùng, kích thước sai, kể cả root directory trùng; root được tính vào giới hạn mục giải nén. Preview và apply xác nhận `accept_omissions=true` nếu có omission. Worker kiểm tra lại manifest thực trước khi tạo đích. Merge giữ nội dung cũ khi xung đột tệp như bản gốc, đọc bằng FD xác minh, không sao chép bit setuid/setgid; replace giữ đổi thư mục nguyên tử và rollback. Docker volume copy áp dụng strict walker.
- Retention local/cloud: phiên mới có omission không kích hoạt retention; kế hoạch thủ công cũng bị khóa nếu bản mới nhất có omission. Chỉ bản không có omission và có bằng chứng restore thử được dùng làm survivor; giữ tối thiểu `min_verified` bản không omission. Maintenance không purge cách ly khi bản mới nhất có omission hoặc thiếu survivor không omission đã restore thử. Các bằng chứng restore mới không được tạo khi chỉ nạp một DB hoặc bản có omission. Quy tắc này chủ động thận trọng **kể cả chỉ bỏ qua socket**; nếu socket luôn tồn tại, kho có thể tăng dung lượng. Kiểm tra kho và lựa chọn nguồn phù hợp, không vô hiệu hóa bảo vệ để giải phóng chỗ.

## 3. Áp dụng cho hai log đã cung cấp

Hai run thất bại ở `pack`, chung thông báo `Nguồn chứa liên kết hoặc tệp đặc biệt.`. Run `8ec84f7d550043feae79d137f69dee5f` đã đến nguồn 2/2, run `1e49ad80c128436b86318648aef0fca1` thất bại rất sớm. `copies` rỗng. Log không có đường dẫn hay loại mục, nên không thể khẳng định đây là Unix socket. Mặc định mới xử lý socket, còn symlink/FIFO/device vẫn báo lỗi rõ ràng. Chạy **Đo dung lượng** và **Chạy ngay** để xác định nguồn thực tế. Nếu cấu hình Job đã sửa, không dùng **Thử lại** phiên lỗi cũ: chức năng này cố ý tái dùng snapshot Job cũ.

## 4. Triển khai và hoàn tác

1. Thực hiện trên host thử trước. Tắt lịch chạy, đợi hàng đợi rỗng, đảm bảo controller không giữ container đã dừng và không có restore đang thực hiện. Sao lưu `.env`, `runtime/`, compose override, khóa và cấu hình hiện tại; giữ image/mã cũ để rollback. Không đưa bản dự phòng chứa khóa lên vị trí công khai.
2. Giải nén bản mã nguồn mới và đối chiếu diff; cập nhật mã trong thư mục cài đặt, **không ghi đè** runtime, `.env`, override, kho backup hoặc thư mục restore. Nếu dùng controller, phải build và tái tạo controller cùng image để helper volume chạy mã mới.
3. Chạy `docker compose config --quiet`, `docker compose build web`, `docker compose up -d --no-deps --force-recreate web worker`. Nếu dùng `-f compose.yaml -f compose.controller.yaml` và override, dùng đúng tập cờ `-f` ở mọi lệnh; tái tạo controller nếu dùng. Không chạy `down -v` trên production. Kiểm tra `docker compose ps`, log web/worker. Nếu đặt `V2_IMAGE` riêng, bảo đảm web và worker sử dụng đúng image mới.
4. Chạy một Job thủ công không bật retention trước; kiểm tra lỗi/coverage, xác minh archive, restore sang đích mới, kiểm tra workload trên môi trường cô lập. Chỉ bật lịch sau khi xác nhận. Đối với kế hoạch restore tạo trước nâng cấp, xem trước lại vì snapshot đích có hợp đồng mới.
5. Nếu rollback, dừng phiên mới và quay lại cả web/worker/controller với image cũ. Bản cũ có thể đọc dữ liệu TAR mới (không thêm loại TAR mới), nhưng không hiểu chính sách/omission mới; **tắt retention và maintenance purge** khi dùng phiên bản cũ để tránh xóa nhầm. Không thay runtime hoặc backup bằng dữ liệu cũ một cách tự động.

## 5. Kiểm thử

`tests/filesystem.py` kiểm thử socket thật, symlink ngoài nguồn/broken link, FIFO, policy, exclusion, mutation race, archive độc hại, hủy, merge, volume copy, mã hóa, chữ ký, manifest, lỗi Worker, retention và bảo trì. `tests/e2e.py` thêm ca HTTP Web → Worker → Backup → Restore xác nhận omission. `tests/local.sh` chạy suite này trong Docker cùng các suite gốc. Xem `docs/filesystem-test-report.md` để biết những phép thử đã chạy trong môi trường phát triển và giới hạn xác minh.
