#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
[[ $EUID == 0 ]] || { echo 'Chạy sudo bash install.sh'; exit 1; }
docker compose version >/dev/null
arch=$(docker info --format '{{.Architecture}}')
case "$arch" in x86_64|amd64) a=amd64;; aarch64|arm64) a=arm64;; armv7l|armv7) a=armv7;; *) echo "Chưa hỗ trợ $arch";exit 1;; esac
if [[ ! -f .env ]]; then
  vol=$(docker info --format '{{.DockerRootDir}}')
  printf 'SOURCE_ROOT=/srv\nVOLUME_ROOT=%s/volumes\nBACKUP_ROOT=/var/backups/rclone-v2\nRESTORE_ROOT=/var/lib/rclone-restore-v2\nPORT=8788\n' "$vol" > .env
fi
read_setting(){ sed -n "s/^$1=//p" .env | tail -1; }
unset SOURCE_ROOT VOLUME_ROOT BACKUP_ROOT RESTORE_ROOT PORT V2_IMAGE
paths=()
for setting in SOURCE_ROOT VOLUME_ROOT BACKUP_ROOT RESTORE_ROOT; do
  p="$(read_setting "$setting")"
  [[ "$p" =~ ^/[a-zA-Z0-9_./-]+$ ]] || { echo "$setting không hợp lệ"; exit 1; }
  p="$(realpath -m "$p")"; [[ "$p" != / ]] || exit 1
  paths+=("$p")
done
paths+=("$(realpath -m runtime)")
for ((i=0;i<5;i++)); do
  for ((j=i+1;j<5;j++)); do
    [[ "${paths[i]}/" != "${paths[j]}/"* && "${paths[j]}/" != "${paths[i]}/"* ]] || { echo 'Thư mục không được chồng lấn.';exit 1; }
  done
done
[[ -d "${paths[0]}" && -d "${paths[1]}" ]] || { echo 'Kiểm tra SOURCE_ROOT / VOLUME_ROOT';exit 1; }
mkdir -p runtime/{web,keys,vault,profiles} "${paths[2]}" "${paths[3]}"
chmod 700 runtime runtime/{web,keys,vault,profiles}
chown root:root "${paths[2]}" "${paths[3]}"
chmod 700 "${paths[2]}" "${paths[3]}"
docker compose config --quiet
if [[ -f "rclone-backup-v2-linux-$a.tar.gz" ]]; then
  docker load -i "rclone-backup-v2-linux-$a.tar.gz"
  docker tag "local/rclone-backup:2-dev-$a" local/rclone-backup:2-dev
elif compgen -G 'rclone-backup-v2-linux-*.tar.gz' >/dev/null; then
  echo "Gói không đúng kiến trúc: $arch";exit 1
else
  docker compose build web
fi
image_arch="$(docker image inspect local/rclone-backup:2-dev --format '{{.Os}}/{{.Architecture}}')"
expect="$a"; [[ "$a" != armv7 ]] || expect=arm
[[ "$image_arch" == "linux/$expect" ]] || { echo "Sai image $image_arch";exit 1; }
docker compose up -d --pull never --no-build --wait
echo "WebUI http://127.0.0.1:$(read_setting PORT)"
echo 'Nếu mới cài: sudo cat runtime/web/setup-token'
