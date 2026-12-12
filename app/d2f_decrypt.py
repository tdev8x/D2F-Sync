"""D2F-Sync • Offline decryption for Windows and Linux. Requires Python 3 and cryptography."""
import argparse
import base64
import getpass
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b'RBV2GCM1'
PUBLIC = b'RBV2X255'


def derive(password, salt):
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode('utf-8'))


def open_bundle(path, password):
    try:
        data = base64.b64decode(path.read_bytes().strip(), validate=True)
        key = derive(password, data[:16])
        plain = AESGCM(key).decrypt(data[16:28], data[28:], b'v2-recovery-1')
        bundle = json.loads(plain)
        if bundle.get('bundle_version') != 2:
            raise ValueError()
        return bundle
    except (InvalidTag, ValueError, AttributeError) as error:
        raise ValueError('Sai mật khẩu mở gói hoặc gói khôi phục không hợp lệ.') from error


def manifest_hint(path):
    if not path.is_file() or path.stat().st_size > 1048576:
        return {}
    try:
        info = json.loads(path.read_bytes())
        return info if isinstance(info, dict) else {}
    except ValueError:
        return {}


def archive_keys(header, hint, bundle, password):
    public = header[:8] == PUBLIC
    salt = header[8:40]
    if bundle is None:
        kid = hint.get('key_id', '')
        if public or not re.fullmatch(r'pp2-[a-f0-9]{32}', str(kid)):
            raise ValueError('Cần gói rclone-v2-keys.txt và mật khẩu mở gói. Chỉ khóa pp2 hỗ trợ mật khẩu cùng manifest.json.')
        keys = [derive(password, bytes.fromhex(kid[4:]))]
    else:
        mapping = bundle.get('archive_identities' if public else 'archive_keys', {})
        names = sorted(mapping, key=lambda name: name != hint.get('key_id'))
        keys = (base64.b64decode(mapping[name], validate=True) for name in names)
    for key in keys:
        if public:
            peer = X25519PublicKey.from_public_bytes(salt)
            key = X25519PrivateKey.from_private_bytes(key).exchange(peer)
        info = b'rclone-backup-v2:x25519' if public else b'rclone-backup-v2:archive'
        yield HKDF(algorithm=hashes.SHA256(), length=32, salt=salt[:16] if public else salt, info=info).derive(key)


def decrypt(path, dest, bundle=None, password='', manifest=None):
    if not path.name.endswith('.tar.gz.enc') or not path.is_file():
        raise ValueError('Hãy chọn tệp .tar.gz.enc.')
    dest.mkdir(exist_ok=True, parents=True)
    output = dest / path.name[:-4]
    if output.exists():
        raise FileExistsError('Tệp đích đã tồn tại: ' + str(output))
    hint = manifest_hint(manifest or path.with_name('manifest.json'))
    with path.open('rb') as src:
        header = src.read(52)
        size = src.seek(0, os.SEEK_END)
        if size < 68 or header[:8] not in (MAGIC, PUBLIC):
            raise ValueError('Tệp bị cắt hoặc sai định dạng D2F-Sync.')
        src.seek(-16, os.SEEK_END)
        tag = src.read(16)
        with tempfile.TemporaryDirectory(dir=dest, prefix='.d2f-') as temp:
            staged = Path(temp) / 'payload'
            for key in archive_keys(header, hint, bundle, password):
                src.seek(52)
                remaining = size - 68
                cipher = Cipher(algorithms.AES(key), modes.GCM(header[40:], tag)).decryptor()
                cipher.authenticate_additional_data(header)
                try:
                    with staged.open('wb') as dst:
                        while remaining:
                            block = src.read(min(1048576, remaining))
                            if not block:
                                raise ValueError('Tệp bị cắt trong lúc đọc.')
                            remaining -= len(block)
                            dst.write(cipher.update(block))
                        dst.write(cipher.finalize())
                except InvalidTag:
                    continue
                if os.name == 'nt':
                    staged.rename(output)
                else:
                    os.link(staged, output)
                return output
    raise ValueError('Sai mật khẩu, thiếu khóa phù hợp hoặc dữ liệu đã bị sửa.')


def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog
    root = tk.Tk()
    root.withdraw()
    try:
        files = filedialog.askopenfilenames(title='Chọn các tệp .tar.gz.enc của cùng một phiên',
                                            filetypes=[('D2F-Sync', '*.tar.gz.enc')])
        if not files:
            return
        use_bundle = messagebox.askyesno('D2F-Sync', 'Dùng gói rclone-v2-keys.txt?\n\nChọn Có cho bản cũ hoặc khóa ngẫu nhiên, X25519.\nChọn Không khi có khóa pp2 và manifest.json cạnh tệp.')
        bundle_path = filedialog.askopenfilename(title='Chọn gói rclone-v2-keys.txt') if use_bundle else None
        if use_bundle and not bundle_path:
            return
        password = simpledialog.askstring('D2F-Sync', 'Mật khẩu mở gói' if use_bundle else 'Mật khẩu tạo khóa pp2', show='*')
        if not password:
            return
        dest = filedialog.askdirectory(title='Chọn thư mục lưu các tệp .tar.gz')
        if dest:
            bundle = open_bundle(Path(bundle_path), password) if use_bundle else None
            for file in files:
                decrypt(Path(file), Path(dest), bundle, password)
            messagebox.showinfo('D2F-Sync', f'Đã giải mã {len(files)} tệp. Mở .tar.gz bằng 7-Zip hoặc tar.')
    except (OSError, ValueError) as error:
        messagebox.showerror('D2F-Sync', str(error))
    finally:
        root.destroy()


def main():
    parser = argparse.ArgumentParser(description='Giải mã tệp D2F-Sync thành .tar.gz ngay trên máy của bạn.')
    parser.add_argument('files', nargs='*', type=Path, help='Các tệp .tar.gz.enc')
    parser.add_argument('--output', '-o', type=Path, help='Thư mục đích, mặc định cạnh tệp gốc')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--bundle', type=Path, help='Gói rclone-v2-keys.txt')
    mode.add_argument('--manifest', type=Path, help='manifest.json của khóa pp2, mặc định cạnh tệp gốc')
    args = parser.parse_args()
    if not args.files:
        if sys.platform.startswith('linux') and (getattr(sys, 'frozen', False) or not os.environ.get('DISPLAY')):
            return parser.print_help()
        return gui()
    password = getpass.getpass('Mật khẩu mở gói: ' if args.bundle else 'Mật khẩu tạo khóa pp2: ')
    bundle = open_bundle(args.bundle, password) if args.bundle else None
    for file in args.files:
        print(decrypt(file, args.output or file.parent, bundle, password, args.manifest))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, EOFError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
