# 万能取件 · 万能视频下载网站 MVP 总结

> 项目周期：2026-11-22 方案确认并完成开发验证；2026-11-28 修复 YouTube 下载、增加代理自动分流、完成目录迁移
> 技术内核：[yt-dlp](https://github.com/yt-dlp/yt-dlp)（官方 Python API 嵌入，零源码修改）

## 一、项目背景与目标

很多同学需要把平台视频保存到本地，但平台下载受限（不支持下载、无法批量、清晰度受限）。目标是做一个「粘贴链接 → 拿到视频文件」的万能下载网站，手机也能用。MVP 只做最核心的下载能力，验证体验后再扩展（视频总结、字幕翻译、付费等）。

已确认的关键决策：服务端中转下载（而非仅解析直链）、预设画质档位（而非原始格式列表）、先本机/局域网自用（不做账号限流）、货运面单风 UI。

## 二、MVP 功能清单

- 粘贴链接（B 站、YouTube、抖音、Twitter/X 等上千平台）→ 识别预览（标题/封面/UP主/时长）
- 画质档位：最佳画质 / ≤1080p / ≤720p / 仅音频 MP3
- 下载进度实时可见：解析中 → 下载中（百分比/速度/剩余时间）→ 合并音视频 → 已签收
- 「已签收」后一键保存文件（中文文件名），支持取消/删除/重试
- 手机可用：局域网地址页脚展示，移动端专属布局
- 境内外自动分流代理：B 站等境内平台强制直连，YouTube 等境外平台走 `PROXY_URL`
- 下载文件服务器保留 30 分钟自动清理；任务并发上限 2

## 三、架构与目录

```
浏览器(原生JS单页) ──HTTP──> FastAPI(app.py) ──> TaskStore(tasks.py 内存任务+线程池2)
                                      │                └─> downloader.py（yt-dlp Python API）
                                      │                       └─> bin/ffmpeg（合并/音频提取）
                                      └─> static/ 前端三件套（无构建步骤）
```

| 文件 | 职责 |
|---|---|
| `app.py` | 路由（parse/tasks/file/health）、URL 校验、静态页托管 |
| `downloader.py` | yt-dlp 封装：档位 format 字符串、进度钩子、取消异常、错误翻译、代理分流 |
| `tasks.py` | 内存任务仓库、有界线程池、TTL 清理线程 |
| `config.py` | 环境变量配置（端口/TTL/并发/代理） |
| `static/` | index.html + style.css + app.js（轮询渲染运单卡） |
| `tools/fetch_ffmpeg.py` | 启动时自动获取静态 ffmpeg（镜像优先） |
| `start.bat` / `stop.bat` | 一键启动（含 PROXY_URL 开关）/ 停止 |
| `tests/` | 26 项 pytest（档位、URL 校验、代理分流、API 冒烟） |

API 共 6 个：`POST /api/parse`、`POST /api/tasks`、`GET /api/tasks(/{id})`、`DELETE /api/tasks/{id}`、`GET /api/tasks/{id}/file`、`GET /api/health`。

## 四、关键实现要点

1. **yt-dlp 零魔改嵌入**：只用 `extract_info(download=False/True)` 两个能力；下载后从 `info['requested_downloads'][0]['filepath']` 拿最终文件（合并后的也算对）；取消 = progress hook 里抛异常。
2. **画质档位 = 一行 format 字符串**（如 `bv*[height<=1080]+ba/b`），MP3 档位 = `ba/b` + `FFmpegExtractAudio` 后处理器。
3. **磁盘文件名 = 任务号**（规避中文/特殊字符落盘问题），友好标题只在 `Content-Disposition`（RFC 5987）响应头中出现。
4. **境内外分流**：境内域名列表（B站/抖音/快手/…含所有 `.cn`）→ `proxy=""` 强制直连；境外 → `PROXY_URL` 或系统环境变量。一次配置，无需按平台切换。
5. **JS 运行时**：yt-dlp 解 YouTube n-sig 签名必需；默认只启用 deno，本机有 Node 则显式传 `js_runtimes={"node": {}}`（注意 Python API 是字典格式，CLI 才是列表）。
6. **前端零依赖**：原生 JS + 1.2s 轮询（活跃任务）/ 4s（空闲），状态无变化不重渲染；「已签收」盖章动画只在状态变化瞬间触发一次；`prefers-reduced-motion` 与键盘焦点可达性齐全。

## 五、踩坑记录（宝贵经验）

| # | 坑 | 现象 | 解法 |
|---|---|---|---|
| 1 | yt-dlp 缺 JS 运行时 | YouTube 报 "Requested format is not available"，实际只剩 storyboard 封面流 | `js_runtimes={"node": {}}`（有 node 才启用）；错误翻译表补该条目 |
| 2 | .bat 编码炸弹 | cmd 用 GBK 解析 UTF-8 中文注释，成对吞字节把 `set PROXY_URL` 整行吃掉，配置静默失效 | bat 必须 100% ASCII 注释 + CRLF 换行（本仓库 start.bat 已修复并注释警告） |
| 3 | GitHub 直连极慢（~10-50KB/s） | 195MB 的 ffmpeg 构建下载两次超时 | 镜像（ghfast.top 等）→ winget → pip `imageio-ffmpeg` 兜底；pip 用清华镜像 |
| 4 | 目录改名时误判"文件分裂" | 改名进行中+服务进程占用句柄，瞬时呈现两目录各有一半文件 | 等稳定后重新核实最终状态，不要基于瞬时状态动手 |
| 5 | 浏览器缓存旧 JS | 改了前端代码页面不更新 | 静态资源引用加版本参数（`app.js?v=mvp2`） |

## 六、验证与质量

- **单元/接口**：26 项 pytest 全部通过（档位字符串、文件名净化、URL 校验、代理分流、API 冒烟、错误翻译）
- **真实端到端**：B 站视频全链路 11 秒完成（解析→下载→ffmpeg 合并 DASH→21.5MB 有效 MP4）；YouTube 720p 经代理下载合并 28MB（ffprobe 确认 AV1+Opus、时长与源一致）；中文文件名 RFC 5987 编码正确
- **分流实验**：故意配置死端口代理 → B 站照常成功（境内绕行生效）、YouTube 失败（境外确实走代理）
- **UI 验证**：浏览器自动化实测桌面 1280 + 移动 390 双视口完整流程（识别→预览→取件→签收→保存），空输入/坏链接/取消/删除均有正确反馈

## 七、已知限制（MVP 定位内）

- B 站 1080p+ / 抖音部分内容需登录 Cookie，未内置（可加 `cookies.txt` 支持）
- playlist 链接只取第一条（批量下载未做）
- 任务列表与文件在内存/磁盘，服务重启即清空；文件 30 分钟 TTL
- 境外平台下载质量依赖用户代理稳定性；yt-dlp 需随平台改版升级（`pip install -U yt-dlp`）

## 八、后续路线

1. 批量/播放列表下载（yt-dlp 原生支持，加任务拆分即可）
2. Cookie 支持（`cookies.txt` 上传或配置路径）
3. 视频总结与字幕翻译（接 LLM API）
4. 付费能力与账号体系（届时引入数据库）
5. 公网部署加固（限流、大小上限、防滥用）
