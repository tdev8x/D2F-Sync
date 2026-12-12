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


def gui(files=()):
    import subprocess
    import tkinter as tk
    from concurrent.futures import ThreadPoolExecutor
    from tkinter import filedialog, ttk

    root = tk.Tk()
    root.title('D2F Decrypt')
    root.configure(bg='white')
    root.columnconfigure(0, weight=1)
    style = ttk.Style()
    family = 'Segoe UI' if os.name == 'nt' else 'DejaVu Sans'
    style.theme_use('clam')
    style.configure('.', background='white', foreground='#152947', font=(family, 10))
    style.configure('Heading.TLabel', font=(family, 17, 'bold'))
    style.configure('Label.TLabel', font=(family, 10, 'bold'))
    style.configure('TButton', padding=(12, 7), background='#edf3fe', borderwidth=0)
    style.configure('Primary.TButton', background='#205adc', foreground='white')
    style.map('Primary.TButton', background=[('disabled', '#667890'), ('active', '#194ac0')])
    style.configure('TEntry', padding=7)
    frame = ttk.Frame(root, padding=(24, 18))
    frame.grid(sticky='ew')
    frame.columnconfigure(0, weight=1)
    sources = ()
    bundle = tk.StringVar()
    use_bundle = tk.BooleanVar()
    dest = tk.StringVar()
    password = tk.StringVar()
    busy = False

    def label(row, text, kind='Label.TLabel'):
        widget = ttk.Label(frame, text=text, style=kind, wraplength=540)
        widget.grid(row=row, columnspan=2, sticky='w', pady=(10, 5))
        return widget

    def button(row, text, action):
        widget = ttk.Button(frame, text=text, command=action)
        widget.grid(row=row, column=1, sticky='ew', padx=(10, 0))
        return widget

    def entry(row, var):
        widget = ttk.Entry(frame, textvariable=var, width=42, state='readonly', font=(family, 10))
        widget.grid(row=row, sticky='ew')
        return widget

    def show(text='', color='#4a6082'):
        status.configure(text=text, foreground=color)

    def change_mode():
        password.set('')
        if use_bundle.get():
            key_entry.grid()
            key_btn.grid()
            prompt.configure(text='Mật khẩu mở gói khóa')
            show('Chọn gói rclone-v2-keys.txt đã xuất từ Quản trị → Xuất kết nối và khóa.')
        else:
            key_entry.grid_remove()
            key_btn.grid_remove()
            prompt.configure(text='Mật khẩu đã dùng để tạo khóa')
            show('Đã tìm thấy manifest.json. Bạn có thể nhập mật khẩu tạo khóa.' if sources else '')

    def select(paths):
        nonlocal sources
        if not paths:
            return
        paths = tuple(map(Path, paths))
        folder = paths[0].parent
        try:
            if any(p.parent != folder or not p.name.endswith('.tar.gz.enc') for p in paths):
                raise ValueError('Chọn tệp .tar.gz.enc trong cùng một thư mục.')
            hint = manifest_hint(folder / 'manifest.json')
            direct = bool(re.fullmatch(r'pp2-[a-f0-9]{32}', str(hint.get('key_id'))))
            for path in paths:
                with path.open('rb') as stream:
                    magic = stream.read(8)
                    if magic not in (MAGIC, PUBLIC):
                        raise ValueError('Tệp đã chọn không phải bản sao mã hóa của D2F-Sync.')
                    direct = direct and magic == MAGIC
        except (ValueError, OSError) as error:
            show(str(error), '#b12430')
            return
        sources = paths
        selected.set(paths[0].name if len(paths) == 1 else f'{len(paths)} tệp trong {folder.name}')
        dest.set(str(folder / 'Da-giai-ma'))
        key = folder / 'rclone-v2-keys.txt'
        bundle.set(str(key) if key.is_file() else '')
        use_bundle.set(not direct)
        toggle.configure(state='normal' if direct else 'disabled')
        change_mode()
        open_btn.grid_remove()
        if direct or bundle.get():
            secret.focus_set()
        else:
            key_btn.focus_set()

    def choose_key():
        path = filedialog.askopenfilename(title='Chọn gói khóa đã xuất')
        if path:
            bundle.set(path)
            secret.focus_set()

    def choose_dest():
        path = filedialog.askdirectory(title='Nơi lưu tệp đã giải mã')
        if path:
            dest.set(path)
            open_btn.grid_remove()

    def open_folder():
        try:
            if os.name == 'nt':
                os.startfile(dest.get())
            else:
                subprocess.Popen(['xdg-open', dest.get()])
        except OSError:
            show('Hãy mở thư mục ' + dest.get())

    def run():
        nonlocal busy
        if busy:
            return
        if not sources:
            return show('Hãy chọn tệp .tar.gz.enc trước.', '#b12430')
        if use_bundle.get() and not bundle.get():
            return show('Cần chọn gói khóa. Nếu bạn có manifest.json, đặt cạnh bản sao rồi chọn lại tệp.', '#b12430')
        if not password.get():
            secret.focus_set()
            return show('Vui lòng nhập mật khẩu.', '#b12430')
        key = Path(bundle.get()) if use_bundle.get() else None
        target = Path(dest.get())
        pw = password.get()
        password.set('')
        busy = True
        open_btn.grid_remove()
        controls = [pick, key_btn, secret, browse, submit, toggle]
        previous = [w.cget('state') for w in controls]
        for widget in controls:
            widget.configure(state='disabled')
        progress.start()
        show(f'Đang giải mã và kiểm tra {len(sources)} tệp…')
        completed = []

        def work():
            keys = open_bundle(key, pw) if key else None
            for path in sources:
                completed.append(decrypt(path, target, keys, pw))

        def finish():
            nonlocal busy
            if not task.done():
                root.after(100, finish)
                return
            busy = False
            progress.stop()
            for widget, state in zip(controls, previous):
                widget.configure(state=state)
            if completed:
                open_btn.grid()
            error = task.exception()
            if error:
                prefix = f'Đã lưu {len(completed)}/{len(sources)} tệp. ' if completed else ''
                show(prefix + str(error), '#b12430')
                secret.focus_set()
            else:
                show(f'Đã giải mã {len(completed)} tệp. Mở tệp .tar.gz bằng 7-Zip hoặc trình giải nén.', '#097052')

        task = pool.submit(work)
        root.after(100, finish)

    selected = tk.StringVar(value='Chưa chọn tệp')
    label(0, 'D2F Decrypt', 'Heading.TLabel')
    label(1, 'Giải mã ngay trên máy của bạn. Tệp và mật khẩu luôn ở lại trên máy.', 'TLabel')
    label(2, '1. Bản sao mã hóa')
    entry(3, selected)
    pick = button(3, 'Chọn tệp…', lambda: select(filedialog.askopenfilenames(
        title='Chọn bản sao trong cùng một phiên', filetypes=[('D2F-Sync', '*.tar.gz.enc')])))
    label(4, '2. Mở khóa')
    toggle = ttk.Checkbutton(frame, text='Dùng gói khóa đã xuất', variable=use_bundle, command=change_mode, state='disabled')
    toggle.grid(row=5, columnspan=2, sticky='w', pady=(0, 5))
    key_entry = entry(6, bundle)
    key_btn = button(6, 'Chọn gói…', choose_key)
    prompt = label(7, '', 'TLabel')
    secret = entry(8, password)
    secret.configure(show='*', state='normal')
    secret.grid(columnspan=2)
    label(9, '3. Nơi lưu tệp .tar.gz')
    entry(10, dest)
    browse = button(10, 'Đổi nơi lưu…', choose_dest)
    progress = ttk.Progressbar(frame, mode='indeterminate')
    progress.grid(row=11, columnspan=2, sticky='ew', pady=(16, 0))
    status = label(12, '', 'TLabel')
    open_btn = ttk.Button(frame, text='Mở thư mục', command=open_folder)
    open_btn.grid(row=13, sticky='w')
    open_btn.grid_remove()
    submit = button(13, 'Giải mã', run)
    submit.configure(style='Primary.TButton')
    secret.bind('<Return>', lambda event: run())
    root.protocol('WM_DELETE_WINDOW', lambda: show('Vui lòng chờ xử lý xong.') if busy else root.destroy())
    change_mode()
    select(files)
    with ThreadPoolExecutor(max_workers=1) as pool:
        root.mainloop()


def main():
    parser = argparse.ArgumentParser(description='Giải mã tệp D2F-Sync thành .tar.gz ngay trên máy của bạn.')
    parser.add_argument('files', nargs='*', type=Path, help='Các tệp .tar.gz.enc')
    parser.add_argument('--output', '-o', type=Path, help='Thư mục đích, mặc định cạnh tệp gốc')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--bundle', type=Path, help='Gói rclone-v2-keys.txt')
    mode.add_argument('--manifest', type=Path, help='manifest.json của khóa pp2, mặc định cạnh tệp gốc')
    parser.add_argument('--gui', action='store_true', help='Mở cửa sổ giải mã')
    args = parser.parse_args()
    if not args.files or args.gui or (os.name == 'nt' and getattr(sys, 'frozen', False)):
        if sys.platform.startswith('linux') and not os.environ.get('DISPLAY'):
            return parser.print_help()
        return gui(args.files)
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
