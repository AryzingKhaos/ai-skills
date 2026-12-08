#!/usr/bin/env python3
"""Download one Telegram message with tdl and a temporary Desktop login."""
import argparse
import errno
import json
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

ANSI = re.compile(rb"\x1b\[[0-9;?]*[ -/]*[@-~]")
OPTION = re.compile(rb"(?m)^[ \t]*[^\w\r\n]{0,12}([0-9]{1,19})[ \t]*\r?$")
DESKTOP = Path.home() / "Library/Application Support/Telegram Desktop"
DEFAULT_DIR = Path.home() / "workspace/aiDownload"
DEFAULT_ACCOUNT_ID = "5189825826"


class Problem(Exception):
    pass


def message_link(url):
    parts = urlsplit(url)
    match = re.fullmatch(r"/([a-zA-Z][a-zA-Z0-9_]*|c/[1-9][0-9]*)/([1-9][0-9]*)/?", parts.path)
    if (parts.scheme != "https" or parts.netloc != "t.me" or not match
            or parts.query not in ("", "single", "single=1") or parts.fragment):
        raise Problem("需要单条消息的 https://t.me/频道/编号 或 https://t.me/c/频道编号/消息编号 链接，可带 ?single。")
    return "https://t.me" + parts.path.rstrip("/"), match[1].replace("/", "-"), match[2]


def desktop_menu(base, desktop, account=None):
    """With no account, stop at the selector. Otherwise verify tdl's selected ID."""
    argv = base + ["login", "-T", "desktop", "-d", str(desktop)]
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.environ["TERM"] = "xterm"
            os.execv(argv[0], argv)
        finally:
            os._exit(127)

    buf = b""
    phase = "menu"
    deadline = time.monotonic() + 22
    try:
        while time.monotonic() < deadline:
            readable = select.select([fd], [], [], 0.2)[0]
            if readable:
                try:
                    chunk = os.read(fd, 16384)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                buf = (buf + chunk)[-65536:]
                # The survey terminal library waits for a cursor-position reply.
                while b"\x1b[6n" in buf:
                    buf = buf.replace(b"\x1b[6n", b"", 1)
                    os.write(fd, b"\x1b[1;1R")
                continue

            screen = ANSI.sub(b"", buf)
            menu = screen.partition(b"Choose a user id:")[2]
            options = list(dict.fromkeys(x.decode() for x in OPTION.findall(menu)))
            if phase == "menu" and options:
                if account is None:
                    # Survey paginates long menus. An incomplete list cannot prove uniqueness.
                    if len(options) >= 7:
                        raise Problem("账户列表可能分页，请使用完整 --account-id。")
                    return options
                if account in options:
                    for _ in range(options.index(account)):
                        os.write(fd, b"\x1b[B")
                        time.sleep(0.12)
                    os.write(fd, b"\r")
                    phase = "import"
                else:
                    os.write(fd, account.encode())
                    phase = "filtered"
                buf = b""
            elif phase == "filtered":
                filtered = list(dict.fromkeys(x.decode() for x in OPTION.findall(screen)))
                if filtered == [account]:
                    os.write(fd, b"\r")
                    buf = b""
                    phase = "import"
            elif phase == "import" and b"logout existing desktop session?" in screen:
                if b"Import " + account.encode() + b" successfully" not in screen:
                    raise Problem("tdl 选中的账号与指定 ID 不符。")
                os.write(fd, b"n\r")
                phase = "done"

        else:
            raise Problem("等待 tdl 桌面账号选择器超时。")
        if phase != "done":
            raise Problem("无法确认桌面账号。请检查账号 ID、Desktop 登录状态、本地密码及 tdl 版本。")
        _, status = os.waitpid(pid, 0)
        pid = None
        if status:
            raise Problem("tdl 未完成桌面会话导入。")
    finally:
        if pid is not None:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)
        os.close(fd)


def self_matches(base, account, suffix):
    result = subprocess.run(base + ["whoami", "--verbose"], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
    data = ANSI.sub(b"", result.stdout).partition(b"User:")[2].lstrip()
    try:
        profile, _ = json.JSONDecoder().raw_decode(data.decode())
        user_id = str(profile.get("ID", profile.get("id")))
        phone = profile.get("Phone", profile.get("phone"))
        if result.returncode or user_id != account or not isinstance(phone, str) or not phone:
            raise ValueError()
    except (ValueError, AttributeError):
        raise Problem("本人账号核对失败，请检查连接和 tdl-whoami 扩展。") from None
    return phone.endswith(suffix)


def save(base, link, output):
    url, channel, number = link
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output, prefix=".telegram-part-") as tmp:
        # Use a fixed prefix and tdl's filename sanitizer inside the private staging folder.
        args = base + ["dl", "-u", url, "-d", tmp, "--group=false", "--template", "media-{{ filenamify .FileName }}"]
        with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT) as proc:
            tail = b""
            try:
                for chunk in iter(lambda: proc.stdout.read(65536), b""):
                    tail = (tail + chunk)[-8192:]
                code = proc.wait()
            except BaseException:
                proc.kill()
                raise
        if code:
            err = re.search(rb"\b(CHANNEL_PRIVATE|MESSAGE_ID_INVALID|FLOOD_WAIT_\d+|AUTH_KEY_UNREGISTERED|FILE_REFERENCE_EXPIRED)\b", tail)
            raise Problem("tdl 下载失败：" + (err[1].decode() if err else f"退出码 {code}"))
        items = list(Path(tmp).iterdir())
        if len(items) != 1 or items[0].is_symlink() or not items[0].is_file():
            raise Problem("未得到唯一的已完成附件。")
        source = items[0]
        size = source.stat().st_size
        if size == 0 or source.suffix.lower() in (".tmp", ".part"):
            raise Problem("附件为空或传输未完成。")
        ext = source.suffix.lower()
        dest = output / ("telegram-" + channel + "-" + number + (ext if re.fullmatch(r"\.[a-z0-9]{1,10}", ext) else ".bin"))
        os.link(source, dest)  # Atomic, same filesystem, never replaces an existing file.
        print(f"{dest}  ({size:,} bytes)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?")
    parser.add_argument("--lookup", action="store_true", help="仅返回与手机尾号匹配的用户 ID")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--account-id", default=DEFAULT_ACCOUNT_ID, help="下载用的 Telegram 用户 ID，默认 %(default)s")
    choice.add_argument("--phone-last4")
    parser.add_argument("--output", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--desktop", type=Path, default=DESKTOP)
    parser.add_argument("--tdl", default="tdl")
    args = parser.parse_args()
    if args.lookup and (not args.phone_last4 or args.url):
        parser.error("--lookup 只接受 --phone-last4 和环境选项")
    if not args.lookup and not args.url:
        parser.error("请提供 Telegram 消息链接")
    link = message_link(args.url) if args.url else None
    if args.account_id is not None and not re.fullmatch(r"[1-9][0-9]{0,18}", args.account_id):
        parser.error("需要完整的十进制 Telegram 用户 ID")
    if args.phone_last4 is not None and not re.fullmatch(r"[0-9]{4}", args.phone_last4):
        parser.error("手机号尾号需要四位数字")
    tdl = shutil.which(args.tdl)
    if not tdl:
        raise Problem("未找到 tdl，请按 SKILL.md 准备工具。")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="tdl-single-") as store:
        base = [tdl, "--storage", "type=bolt,path=" + store, "--reconnect-timeout", "30s"]
        account = args.account_id
        if args.phone_last4:
            candidates = desktop_menu(base + ["-n", "selector"], args.desktop)
            matches = []
            for candidate in candidates:
                with tempfile.TemporaryDirectory(prefix="check-") as check:
                    session = [tdl, "--storage", "type=bolt,path=" + check, "--reconnect-timeout", "30s", "-n", "self"]
                    desktop_menu(session, args.desktop, candidate)
                    if self_matches(session, candidate, args.phone_last4):
                        matches.append(candidate)
            if len(matches) != 1:
                raise Problem(f"尾号匹配 {len(matches)} 个账号，请核对后指定完整用户 ID。")
            account = matches[0]
        if args.lookup:
            print(account)
            return
        session = base + ["-n", "download"]
        desktop_menu(session, args.desktop, account)
        save(session, link, args.output.expanduser().resolve())


def cancel(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGHUP, cancel)
    try:
        main()
    except (Problem, OSError, subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
        sys.exit(str(exc) if not isinstance(exc, KeyboardInterrupt) else "下载已取消。")
