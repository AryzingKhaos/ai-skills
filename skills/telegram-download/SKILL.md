---
name: telegram-download
description: 从用户给出的单条 Telegram 消息链接自动、静默地下载视频或其他附件到本地。适用于用户要求把 t.me 附件保存到目录、只下载不看内容，或按手机号后四位核对本机 Telegram Desktop 的用户 ID。
---

# Telegram 单条附件下载

使用本机已登录的 Telegram Desktop 和开源命令行工具 tdl。脚本在后台调用客户端，每次只请求链接指定的那条消息。默认保存到 `~/workspace/aiDownload`；用户指定的目录优先。保持消息正文、标题、画面和原始文件名不出现在对话里。下载模式不需要打开浏览器、播放视频或让用户点下载。

## 选择账号

- 默认使用 Telegram 用户 ID `5189825826`。用户只给消息链接时，直接省略账号参数下载。
- 用户指定其他完整用户 ID 时，通过 `--account-id` 覆盖默认值。
- 只知道手机号后四位时，使用 `--phone-last4`。它会依次临时连接候选账号，调用各自的本人资料接口核对。涉及多个账号时，确认用户已授权这个范围；已有授权直接执行。只有唯一匹配时才下载。
- 如果用户只想查对应的用户 ID，运行 `--lookup --phone-last4`。后续同一任务可直接用该 ID 下载。

## 运行

以下命令从本 skill 目录执行，替换示例链接和账号。脚本支持标准公开消息链接和 `https://t.me/c/频道编号/消息编号`，保留单条消息语义，包括带 `?single` 的相册链接。

```sh
python3 scripts/telegram_download.py 'https://t.me/example_channel/42?single'
python3 scripts/telegram_download.py 'https://t.me/example_channel/42' --phone-last4 0123
python3 scripts/telegram_download.py --lookup --phone-last4 0123
```

正常退出后，以脚本返回的绝对路径和字节数为准，给用户可点击的本地文件链接。文件名含频道和消息编号，同一目录下来自不同频道的同编号消息可以共存。同名文件已存在时会保留原文件并报错；需要再次保存时可指定另一目录。无附件、权限不足或传输中断时报告实际错误。

## 工具准备

- 环境为 Python 3 和带伪终端的 macOS/Linux。本流程在 macOS 的官网下载版 Telegram Desktop 上验证过。macOS 默认读取 `~/Library/Application Support/Telegram Desktop`；其他布局可用 `--desktop` 指定含 `tdata` 的客户端目录。
- 优先使用 PATH 中的 `tdl`，也可以通过 `--tdl /绝对路径/tdl` 指定。缺失时，由执行者根据系统架构从官方 Release 下载并核对发行方 SHA-256，再运行脚本。本流程验证过 tdl v0.20.4。[tdl 官方发行包](https://github.com/iyear/tdl/releases/tag/v0.20.4)
- 只有按手机号核对才需要作者的 `tdl-whoami` 扩展。通过 `tdl extension list` 检查；缺失时由执行者用 `tdl extension install iyear/tdl-whoami` 安装。如果仅为本次核对临时安装，结束后移除这次安装的扩展。直接按 ID 下载无需扩展。[扩展说明](https://github.com/iyear/tdl-whoami)
- 账号选择走 tdl 自带的 Desktop 登录流程，使用独立临时存储，保留原桌面登录。不要把会话、完整手机号或账号映射写入 skill 仓库。网络受限时按运行环境的联网授权机制执行。
