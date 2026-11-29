# 万能取件 · 万能视频下载网站（MVP）

粘贴链接 → 选画质 → 下载保存。基于 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 内核，支持上千个平台的视频下载，手机和电脑浏览器都能用。

> 项目总结（背景/架构/踩坑/验证/路线）：[docs/mvp-summary.md](docs/mvp-summary.md)

## 快速开始

```
start.bat    启动服务（改了 PROXY_URL 等配置后，先 stop.bat 再 start.bat 才生效）
stop.bat     停止服务，释放 8000 端口
```

双击运行即可（首次会自动建 venv、装依赖、准备 ffmpeg），然后浏览器打开：

- 本机：<http://127.0.0.1:8000>
- 手机（同一 Wi-Fi）：页脚会显示局域网地址，如 `http://192.168.x.x:8000`

## 使用

1. 粘贴视频链接（B 站、YouTube、抖音、Twitter/X 等均支持）
2. 点「识别链接」，确认标题和封面
3. 选画质档位：最佳画质 / ≤1080p / ≤720p / 仅音频 MP3
4. 点「开始取件」，进度条走完出现「已签收」，点「保存文件」即可下载到本地

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.13 + FastAPI + uvicorn |
| 下载内核 | yt-dlp（官方 Python API 嵌入，零魔改） |
| 音视频合并 | ffmpeg（静态版，放 `bin/`；无 ffmpeg 时自动回退 `imageio-ffmpeg`） |
| 任务管理 | 内存任务仓库 + 线程池（并发 2），无数据库 |
| 前端 | 原生 HTML/CSS/JS 单页（货运面单风），无构建步骤 |

## 目录

```
app.py            FastAPI 路由 + 静态页托管
downloader.py     yt-dlp 封装（解析/下载/进度/取消/错误翻译/代理分流）
tasks.py          内存任务仓库 + TTL 自动清理
config.py         配置（环境变量可覆盖）
static/           前端三件套
tools/            fetch_ffmpeg.py 下载静态 ffmpeg
tests/            pytest 测试（26 项）
downloads/        下载暂存目录（自动清理）
bin/              ffmpeg / ffprobe
start.bat         一键启动（顶部有 PROXY_URL 代理开关）
stop.bat          停止服务
```

## 配置（环境变量）

| 变量 | 默认 | 说明 |
|---|---|---|
| `PORT` | 8000 | 服务端口 |
| `HOST` | 0.0.0.0 | 监听地址 |
| `FILE_TTL_MINUTES` | 30 | 文件保留时长，过期自动删除 |
| `MAX_CONCURRENT_DOWNLOADS` | 2 | 同时下载任务数 |
| `PROXY_URL` | （空） | 境外平台代理地址；境内平台自动直连，不设则全直连 |

代理：**自动分流，无需手动切换**。在 `start.bat` 顶部设置 `PROXY_URL`（如 `http://127.0.0.1:7890`）后，YouTube 等境外平台自动走代理，B 站、抖音等境内平台始终直连不绕路。不设置时全部直连（境内平台不受影响）。页脚会显示当前代理状态。**改完 start.bat 后必须先双击 `stop.bat` 再双击 `start.bat`，新配置才会生效**（已运行的进程不会读取新配置）。

## 常见问题

- **改了 start.bat 页脚还显示"未配置代理"**：旧服务进程还在跑，配置只在启动时读取。先 `stop.bat` 再 `start.bat`
- **YouTube 报"没有返回可下载的视频流"**：yt-dlp 需要 JS 运行时解签名，本机装了 Node.js 会自动启用；此外直连 YouTube 不稳定，建议在 start.bat 设置 PROXY_URL
- **下载失败提示"需要登录"**：部分平台（如 B 站 1080p+、抖音部分内容）需要登录 Cookie，MVP 暂未内置，后续可加 `cookies.txt` 支持
- **某天突然全都失败**：平台改版了，升级内核即可——编辑 `start.bat` 中的 pip 命令加 `-U`，或手动执行 `.venv\Scripts\python -m pip install -U yt-dlp`
- **文件不见了**：文件在服务器只保留 30 分钟，请及时点「保存文件」
- **手机打不开**：确认手机和电脑在同一 Wi-Fi，且 Windows 防火墙允许了 Python 联网

## 后续路线（非 MVP）

批量/播放列表下载、登录 Cookie 支持、视频总结与字幕翻译、付费能力。

## 测试

```
.venv\Scripts\python -m pytest tests/ -q
```
