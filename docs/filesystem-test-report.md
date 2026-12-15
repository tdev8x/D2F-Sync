# Báo cáo kiểm thử nâng cấp filesystem

## Phạm vi và môi trường

- Mã nguồn đầu vào: `D2F-Sync-main_2.zip`, commit ZIP `50b502c928a411876f63a0a89f35c6b201007874`.
- Đối chiếu hai phiên trong `json.txt`: lỗi `pack` tại kiểm tra loại mục của `archive_io.capture`; không có bản sao được ghi nhận. Không có dữ liệu filesystem máy triển khai, nên không xác định được mục thực tế.
- Môi trường kiểm thử Linux, Python 3.13.5, cryptography 46.0.4, Node 22.16.0. Không có Docker, Rclone, 7-Zip. Các thư mục runtime kiểm thử là thư mục cô lập trong container phát triển; không kết nối Filen hay máy chủ người dùng.

## Kết quả chạy thực tế

| Nhóm | Kết quả | Ghi chú |
|---|---|---|
| `tests/filesystem.py` | 15/15 PASS | Test mới, sử dụng filesystem thật; có mock giới hạn ở biên tích hợp như version Rclone, mount runtime và một số RPC/repository. |
| `tests/unit.py` | 9/10 PASS; 1 bị chặn | `test_seven_zip_password_and_integrity` chạy nhưng gặp `FileNotFoundError: '7z'`; không có binary. |
| Suite tổng hợp | 24/24 PASS | 15 test mới + 9 test gốc không phụ thuộc 7-Zip. |
| Python compile | PASS | `python -m compileall -q app tests package.py` |
| JavaScript syntax | PASS | `node --check` cho app/public, test `.mjs` và gateway/server.js. Không thay thế browser test. |
| Shell syntax | PASS | `bash -n tests/local.sh install.sh`. |
| Docker E2E, browser, controller, database, restart | Đã xác minh trên stack thật | Xem mục «Nghiệm thu bổ sung trên stack Docker thật» bên dưới. |
| Cloud/Rclone/Filen/7-Zip | Cloud thật chưa xác minh | 7-Zip và Rclone có mặt trong image production nên các ca liên quan PASS; «cloud» trong test là volume mô phỏng, chưa phải Filen thật. |

### Các ca mới

1. Socket thật: scan, capture và restore cùng chính sách; tệp thường được giữ.
2. Socket strict, chính sách không loại trừ dump DB/Compose.
3. Symlink ngoài nguồn, broken link, directory link, FIFO bị từ chối mặc định.
4. Exclusion thư mục và symlink chính xác, không đi theo link, không ảnh hưởng thư mục tên gần giống.
5. Skip symlink có chủ đích; từ chối symlink nguồn chính và symlink tổ tiên; không loại trừ chính tệp nguồn.
6. Device luôn reject tại classifier, cấu hình sai bị từ chối. Không tạo device thật trong test.
7. Mẫu omission giới hạn, kiểm tra số lượng và manifest lỗi, tương thích legacy.
8. Mô phỏng race giữa lstat và open, thay đổi nội dung trong khi đọc.
9. Archive có symlink/hardlink/FIFO/device, traversal, root trùng bị từ chối.
10. Tên không thể restore được báo trước khi chụp.
11. Hủy tác vụ tại điểm kiểm tra traversal.
12. Merge giữ nội dung cũ và xattr thường, giữ rollback; volume copy tệp thường, từ chối link; snapshot đích từ chối link.
13. Pipeline local thật: TAR/GZIP thường và AES, ký và kiểm tra manifest, restore, bắt buộc xác nhận omission, retry/reuse, khóa retention, dọn staging khi lỗi; kiểm tra tạo archive local bằng khóa công khai không có khóa riêng local. Chỉ mock version Rclone và ánh xạ đường dẫn runtime/biên nhận, không mock thuật toán archive/crypto/signature/restore.
14. Maintenance chặn purge khi bản mới nhất có omission; dùng repository/biên nhận kiểm thử.
15. Worker ghi lỗi có cấu trúc, ghi coverage khi hoàn tất và không kích hoạt retention; kết hợp capture thật với mock publish boundary.

### Log suite tổng hợp

```text
test_bounded_summary_and_manifest_validation (filesystem.Filesystem.test_bounded_summary_and_manifest_validation) ... ok
test_cancel_stops_capture (filesystem.Filesystem.test_cancel_stops_capture) ... ok
test_default_socket_round_trip_and_scan_agree (filesystem.Filesystem.test_default_socket_round_trip_and_scan_agree) ... ok
test_devices_never_skipped_and_invalid_policy (filesystem.Filesystem.test_devices_never_skipped_and_invalid_policy) ... ok
test_explicit_exclusions_preserve_other_files_and_do_not_follow (filesystem.Filesystem.test_explicit_exclusions_preserve_other_files_and_do_not_follow) ... ok
test_maintenance_does_not_purge_with_omitted_latest (filesystem.Filesystem.test_maintenance_does_not_purge_with_omitted_latest) ... ok
test_merge_and_volume_copy_preserve_regular_files_and_refuse_links (filesystem.Filesystem.test_merge_and_volume_copy_preserve_regular_files_and_refuse_links) ... ok
test_mutation_after_lstat_and_during_capture (filesystem.Filesystem.test_mutation_after_lstat_and_during_capture) ... ok
test_publish_restore_signed_manifest_and_retention (filesystem.Filesystem.test_publish_restore_signed_manifest_and_retention) ... ok
test_restore_rejects_links_devices_duplicates_and_bad_paths (filesystem.Filesystem.test_restore_rejects_links_devices_duplicates_and_bad_paths) ... ok
test_skip_symlinks_only_explicit_and_never_root (filesystem.Filesystem.test_skip_symlinks_only_explicit_and_never_root) ... ok
test_strict_socket_and_generated_sources (filesystem.Filesystem.test_strict_socket_and_generated_sources) ... ok
test_symlink_external_broken_directory_and_fifo_fail_closed (filesystem.Filesystem.test_symlink_external_broken_directory_and_fifo_fail_closed) ... ok
test_unrestorable_name_is_rejected_at_capture_and_scan (filesystem.Filesystem.test_unrestorable_name_is_rejected_at_capture_and_scan) ... ok
test_worker_structured_failure_and_warning (filesystem.Filesystem.test_worker_structured_failure_and_warning) ... ok
test_archive_metadata (unit.Regression.test_archive_metadata) ... ok
test_archive_policy (unit.Regression.test_archive_policy) ... ok
test_compose_recovery (unit.Regression.test_compose_recovery) ... ok
test_dashboard_totals_respect_grants_and_history_window (unit.Regression.test_dashboard_totals_respect_grants_and_history_window) ... ok
test_dst_and_preview (unit.Regression.test_dst_and_preview) ... ok
test_legacy_manifest (unit.Regression.test_legacy_manifest) ... ok
test_migration (unit.Regression.test_migration) ... ok
test_portable_decryption (unit.Regression.test_portable_decryption) ... ok
test_stop_permissions_and_release_after_revoke (unit.Regression.test_stop_permissions_and_release_after_revoke) ... ok

----------------------------------------------------------------------
Ran 24 tests in 0.915s

OK
```

## Nghiệm thu bổ sung trên stack Docker thật (15/12/2026)

Chạy trong image production dựng từ cây mã hiện tại (Python 3.12.16, cryptography 46.0.7, 7-Zip 25.01, rclone 1.76.0), khác môi trường thiếu client của báo cáo gốc:

| Hạng mục | Kết quả |
|---|---|
| `tests/unit.py` | 18/18 OK (7-Zip có mặt nên ca 7z PASS; gồm 8 ca gateway-ux mới) |
| `tests/filesystem.py` | 15/15 OK |
| `tests/restart.py` | PASS |
| `tests/local.sh` (đủ cổng) | build, unit, filesystem, restart, E2E 5/5 PASS, recovery postgres/mariadb/redis exit 0, controller pause/release, volume fixture + nhãn provenance |
| `tests/browser.mjs` (Playwright, Edge) | exit 0 PASS toàn bộ, gồm 3 trạng thái gateway và ca negative |
| Gateway thật + DNS Compose thật | bật: `reason=ok` (0.02 s); tắt: `reason=dns` (1.50 s), thông điệp dịch kèm lệnh bật, không rò rỉ credential |
| Route `remotes/gateway` | admin-only; chưa đăng nhập trả 401 |

Giới hạn còn lại: «cloud» trong test là volume mô phỏng; upload/khôi phục bằng tài khoản Filen thật chưa kiểm chứng.

## Kiểm thử cần hoàn tất trên host thử

Chạy `bash tests/local.sh` trong môi trường Docker riêng. Script dựng stack thử, chạy `tests/unit.py`, `tests/filesystem.py`, `tests/restart.py`, E2E API, recovery database và controller volume; dọn các volume thử của stack đó. Không áp dụng lệnh dọn thử lên stack production. Chạy thêm browser suite theo hướng dẫn dự án nếu cần xác minh bố cục UI. Sau đó kiểm thử Job thật với mount có socket/symlink, upload và restore ở một thư mục cô lập trên đúng remote đã dùng.

**Kết luận:** bản nâng cấp đã qua kiểm thử filesystem, hồi quy, Docker E2E/controller/volume và browser suite trên stack thử thật (15/12/2026); VPS đã deploy bản gateway-ux và chạy healthy. Cloud Filen thật vẫn chưa nghiệm thu. Giữ symlink fail/skip, không mở hỗ trợ tái tạo symlink. Tính đầy đủ của dữ liệu thực tế phụ thuộc policy Job và workload; với nguồn chứa `node_modules`, nên loại trừ chính xác thư mục này hoặc đặt symlink=skip và chấp nhận omission khi khôi phục.
