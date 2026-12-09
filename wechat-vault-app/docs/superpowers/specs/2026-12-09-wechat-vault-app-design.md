# 微信本地库浏览器（wechat-vault-app）设计文档

- 日期：2026-12-09
- 状态：待用户评审
- 部署位置：`uav-visualization-system/wechat-vault-app/`（用户指定，子目录隔离，不影响无人机项目现有代码）
- 上游依赖：[mcncarl/yichen-skills](https://github.com/mcncarl/yichen-skills) `yichen-wechat-local-vault` skill（MIT）

## 1. 背景与目标

上游 skill 提供 Windows 微信本地库的采集（`windows capture`）、解密与只读查询（`snapshot` 子命令），但只有命令行入口。本项目在其外包一层图形界面，做成双击即用的 Windows 程序：

1. **一站式**：GUI 内完成「刷新快照」（采集+增量解密）与「浏览查询」
2. **Word 导出**：按时间顺序导出发言人+文字+原图到 .docx，剔除无关内容，尽量简洁
3. **零内部耦合**：不修改上游代码，只通过 CLI 的 JSON 输出交互；上游更新时整体替换 `vendor/scripts`

仅限个人自用（用户本人微信账号、本人 Windows 机器），不做分发。

## 2. 已确认决策

| 决策点 | 结论 | 备注 |
|---|---|---|
| 目标平台 | Windows 电脑（微信数据所在机器） | Mac 仅用于开发与纯逻辑单测 |
| 功能范围 | 采集+查询一站式 | 含「刷新快照」按钮 |
| GUI 方案 | 本地 Web UI（方案一） | 后端仅监听 127.0.0.1，浏览器访问 |
| 程序形态 | 绿色文件夹 + 内嵌 CPython 3.12 AMD64 | 不做 PyInstaller 单 exe（见 §8） |
| 导出过滤 | 只保留文字（type 1）和图片（type 3） | 其余类型全部剔除 |
| 项目位置 | `uav-visualization-system/wechat-vault-app/` | 用户坚持放已有项目内，子目录隔离 |

## 3. 总体架构

```
┌─ wechat-vault-app（绿色文件夹，Windows 双击启动）─────────────┐
│ app/                                                          │
│   server.py          标准库 http.server，ThreadingHTTPServer    │
│   vault_runner.py    subprocess 封装：vault_cli.py + JSON 收发   │
│   snapshot_state.py  latest.json 读取、attach 路径、账号选择缓存  │
│   word_export.py     消息合并过滤 + 自研 docx 写入器（OOXML）    │
│   static/            index.html / app.js / style.css（无框架）  │
│ vendor/scripts/      上游 vault 脚本原样拷贝（含引用版本号）      │
│ runtime/             嵌入式 CPython 3.12 AMD64 + zstandard     │
│ 启动.bat / launcher  拉起服务 + 自动开浏览器                    │
└──────────────────────────────────────────────────────────────┘
```

数据流：浏览器 → server.py → vault_runner.py（subprocess `python vault_cli.py ... --format json`）→ JSON → server.py → 浏览器。采集与导出为后台任务，前端轮询进度。

## 4. 模块设计

### 4.1 vault_runner.py

- 职责：拼装 CLI 参数、subprocess 执行、捕获 stdout JSON、超时与错误归一化
- 所有命令返回 `(ok, data_or_error)`；错误信息原样透传 CLI 的中文提示
- 采集命令以 `--scope all` 启动：无有效旧快照时自动 `--mode full`，有则 `--mode incremental`
- 上游 capture **运行期间无流式进度输出**（静默运行；成功时结束时输出单行 JSON 回执含快照路径，失败输出 `{"status":"failed","reason":...}` 且退出码 2）——进度面板显示已耗时与阶段提示，完成时解析回执
- 关键命令映射（均已核实存在）：
  - `windows discover`、`windows capture --scope all --mode full|incremental --source-id X`、`windows images CHAT_ID --snapshot P --message-id ... --decode`
  - `snapshot --snapshot P status / sessions / unread / chats --query / history CHAT_ID --start --end --limit --offset --type / search / stats`
- 注意：`snapshot`/`windows` 必须是 vault_cli.py 的**第一个参数**（上游 main 里显式分发）；`windows discover/capture` 的解析器**不支持 `--format` 参数**（输出本身即 JSON），其余命令由 runner 追加 `--format json`

### 4.2 snapshot_state.py

- 读取 `%LOCALAPPDATA%\YichenWeChatVault\windows-live\snapshots\latest.json` 获得最新有效快照路径
- 记录最近一次 discover 的 db_root → attach 目录推导结果，供显式 `snapshot images --attach-dir` 使用
- 快照路径、账号 source_id 只存本机应用数据目录，不进项目目录

### 4.3 word_export.py

- 输入：chat_id、display_name、时间范围、snapshot 路径
- 步骤：
  1. 分页拉取：`history CHAT_ID --type text` 与 `--type image` 各自 `--limit 5000 --offset 递增` 循环至短页（单页上限 5000 已核实）
  2. 图片解码：将图片类消息的 `message_id` 按 100 个一批，调用 `windows images CHAT_ID --snapshot P --message-id ... --decode`（精确取图，绕开单次 limit 上限；attach 目录由 manifest source_id 自动发现）；输出按 `message_id → preview_path` 对齐（图片条目含 message_id，已核实）
  3. 合并：两类消息按 timestamp 排序；图片插入 `preview_path`（上游已按高清>原图>缩略图取最清晰副本）
  4. 过滤：仅保留 type 1 文字与 type 3 图片；撤回(10002)/系统(10000)/语音/视频/文件/链接/红包/转账提示/表情全部丢弃
  5. 生成 docx：**自研 OOXML 写入器**（stdlib zipfile + 手写 XML，零第三方依赖）——嵌入式 Python 环境装 python-docx 需引入 lxml 及其 VC 运行库风险，自研更可控。A4、微软雅黑；页首摘要行（会话名、时间范围、消息条数、导出时间）；正文一天一条日期分隔行，消息行 `HH:MM 发言人：内容`；图片按页宽缩放插入（自解析 PNG/JPEG 头取尺寸，无需 Pillow），行首带 `HH:MM 发言人：[图片]`；私聊中自己的消息省略发言人名——方向为 unknown 时（上游默认不猜方向）改为标注实际返回的方向值
- 输出：`微信聊天-{会话名}-{起YYYYMMDD}-{止YYYYMMDD}.docx`，由 server 提供下载（Content-Disposition），用户在浏览器选保存位置
- 解码失败的图片保留占位行 `[图片未解码：原因]`，不中断导出

### 4.4 server.py

标准库 `http.server.ThreadingHTTPServer` + 手写路由，共 14 个接口：

| 接口 | 方法 | 说明 |
|---|---|---|
| `/api/status` | GET | 最新快照状态（路径、时间、profile、库数、integrity_gaps） |
| `/api/capture/discover` | GET | 账号列表（匿名 source_id、库数、PID） |
| `/api/capture/start` | POST | `{source_id, mode}` 启动后台采集 |
| `/api/capture/status` | GET | 采集进度（运行/完成/失败 + 日志尾部） |
| `/api/sessions` | GET | `--limit 100` |
| `/api/unread` | GET | 未读列表 |
| `/api/chats` | GET | `--query` 模糊找会话 |
| `/api/history` | GET | chat_id + start/end/offset/type，消息分页 |
| `/api/search` | GET | 单会话或全局关键词 |
| `/api/stats` | GET | 消息总数、类型分布、排行 |
| `/api/image` | GET | 单条图片消息解码预览（chat_id + message_id，前端 `<img>` 直连） |
| `/api/export/start` | POST | `{chat_id, start, end}` 启动 Word 导出 |
| `/api/export/status` | GET | 导出进度（已拉取 N 条、解码 M 张） |
| `/api/export/download` | GET | 下载生成的 docx |

安全：仅绑定 127.0.0.1；不提供任何写上游数据的接口；静态文件仅白名单三个文件。

### 4.5 前端 static/

- 单页、原生 JS、零 CDN 依赖（离线可用）
- 视图：首页（快照状态+刷新按钮+采集日志面板）、会话列表、聊天详情（气泡流、日期分隔、图片 lightbox、时间筛选、无限滚动分页）、搜索、导出对话框（时间范围选择+进度）
- 采集日志每 1.5s 轮询；微信未运行时按 CLI 返回提示引导用户先打开微信
- 全程只显示备注名/群昵称，不请求 `--include-identifiers`

## 5. 采集流程（刷新快照）

1. `windows discover`（不读内存）→ 账号列表；多账号必须用户手选（上游红线：不自动选最近账号）
2. 微信未运行/未签名 → 展示 CLI 中文错误，提示先打开微信登录
3. 后台执行 capture（首次自动 `--mode full`，之后 incremental）；运行期无流式输出，进度面板显示已耗时与阶段提示，结束时解析回执 JSON 展示结果摘要
4. 成功：`latest.json` 自动指向新快照（不可变快照语义保留），前端刷新状态
5. 失败：仅展示错误与日志尾部，旧快照不受影响，页面继续可用旧快照浏览
6. 并发约束：同一时间只允许一个采集任务；导出任务与采集任务互斥（避免快照切换中途读到不一致视图）

## 6. 打包与构建

- `build.py`（Mac 可跑）：组装绿色文件夹
  1. 下载 Windows 嵌入式 CPython 3.12.10 AMD64 zip（官方 python.org）；zstandard==0.25.0 wheel 用 `pip download --platform win_amd64 --python-version 3.12 --only-binary=:all:` 获取并按上游 requirements.lock 核对 sha256
  2. 拷贝 `app/` + `vendor/scripts/`（上游脚本在仓库内 vendored，指定 commit，不联网拉取）
  3. wheel 解压即装：解到 `runtime/Lib/site-packages/`；编辑 `python312._pth` 增补三行路径 `Lib/site-packages`、`..\app`、`..\vendor\scripts`（保持隔离：不启用 import site、不受 PYTHONPATH 影响；嵌入式隔离模式不自动加脚本目录，故须显式列路径）
  4. 产出 `dist/wechat-vault-app/` + `启动.bat`（`runtime\pythonw.exe app\server.py`）；服务绑定 127.0.0.1:8765（占用则顺延 8766-8775），绑定成功后由服务端 `webbrowser.open` 拉起浏览器
- 不做单 exe 的理由：① subprocess 架构需要真实解释器，PyInstaller 内无解释器，被迫强耦合 import 内部模块；② 读进程内存+解密数据库的 PyInstaller exe 几乎必被 Defender 误报，嵌入式 python.exe 为微软签名，误报概率低
- ARM64 Windows：使用 AMD64 嵌入式 Python 的兼容运行环境（上游已实测该组合），原生 ARM64 微信不支持（上游明确边界）

## 7. 测试策略

- **Mac 可跑单测**（pytest，CI 用 GitHub Actions windows-latest + macos-latest）：
  - word_export：合成消息 JSON（text/image/各杂类）→ 过滤、排序、日期分组、发言人省略逻辑；假图片文件 → docx 生成后解包 XML 断言（zipfile 读 document.xml，断言段落文本与图片关系条目；无 python-docx 依赖）
  - vault_runner：mock subprocess 验证参数拼装（snapshot/windows 必须第一位、discover/capture 不追加 --format）、JSON 解析、超时/失败归一化
  - server：本地起服务，mock vault_runner，验证 13 个接口与静态文件白名单
- **Windows 真机验收清单**（用户执行，文档化勾选）：discover → 选账号 → 首次全量采集 → 浏览会话/搜索/统计 → 增量刷新 → 挑一个含图会话导出 Word → 打开核对（顺序、发言人、原图清晰度、无关内容已剔除）
- 验收环境基线：Windows 11 + 微信 4.1.15.56 或 4.2.0.11（上游已实测版本）

## 8. 风险与限制

| 风险 | 应对 |
|---|---|
| 微信版本升级破坏采集（密钥偏移/库结构变化） | 上游更新后替换 vendor/scripts 即可；界面明确展示"上游适配版本" |
| 超大库（>1GiB 分片）采集失败 | capture 参数透传 `--max-db-mib`（高级选项，默认 512） |
| 图片解码缺密钥/附件缺失 | 导出保留占位行并标注原因，不中断 |
| Defender/杀软告警 | 绿色文件夹 + 微软签名 python.exe；README 说明加白名单方法 |
| 与无人机项目同仓库 | 全部文件限定在 wechat-vault-app/ 子目录；父级 .gitignore 的 `dist`/`node_modules` 规则恰好覆盖构建产物；另加子目录级 .gitignore（runtime/、__pycache__、*.pyc） |

## 9. 隐私红线（沿用上游）

- 明文库、快照只在 `%LOCALAPPDATA%\YichenWeChatVault` 私密目录；密钥不落盘、不显示
- 界面与导出默认隐藏 wxid/微信号；不提供 `--include-identifiers` 选项
- 导出的 docx 含聊天正文，用户自选保存位置；程序不联网，无任何上传
- 仅本人账号、本人机器自用，不分发

## 10. 范围外

- 语音/视频/文件本体导出（用户要求"尽可能简洁"，仅文字+图片）
- 朋友圈、收藏、转账汇总、digest-source 的 GUI（CLI 保留可用，后续可加）
- Mac vault 模式查询界面（本次只做 Windows）
- 任何自动化操作微信界面的功能

## 11. 交付物

1. `wechat-vault-app/` 完整源码（app + vendor + build.py + tests + README）
2. 构建产物 `dist/wechat-vault-app/`（绿色文件夹，位于项目目录内；双击 `启动.bat` 运行；如需单文件形态，另行打包 7z SFX 自解压 exe，架构不变）
3. Windows 真机验收清单文档
