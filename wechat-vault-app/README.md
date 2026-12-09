# wechat-vault-app 微信本地库浏览器

为上游 [yichen-skills/yichen-wechat-local-vault](https://github.com/mcncarl/yichen-skills) 提供的
Windows 微信本地库 CLI 套上图形界面：双击启动、浏览器使用。

**仅限个人自用：本人账号、本人 Windows 机器。不分发、不采集他人数据。**

## 功能

- 刷新快照：一键发现账号 → 全量/增量采集与解密（不可变快照，失败不影响旧快照）
- 浏览：最近会话、未读、聊天记录（气泡流、图片、时间/类型筛选、全局或单会话搜索）
- 导出：选定会话与时间范围 → Word（.docx），只含文字与图片，按时间排序，图片取本地最清晰副本

## 构建（在 Mac 或 Linux 上）

    cd wechat-vault-app
    python3 build.py

产物 `dist/wechat-vault-app/` 为绿色文件夹，整体拷贝到 Windows。

## 使用（Windows）

1. 将 `dist/wechat-vault-app/` 拷贝到 Windows 机器任意本地目录（如 `D:\wechat-vault-app`）
2. 登录微信（受支持版本：4.1.15.56 / 4.2.0.11）
3. 双击 `启动.bat` → 浏览器自动打开 `http://127.0.0.1:8765/`
4. 首页点「刷新快照」→ 选择账号 → 等待采集完成 → 「会话」页浏览
5. 进入会话后「导出 Word」→ 选择时间范围 → 完成后浏览器下载

## 常见问题

- **杀软/Defender 告警**：程序需读取微信进程内存提取解密密钥，属于敏感行为。python.exe 为微软签名可执行文件；如仍告警，将整个文件夹加入信任。
- **端口占用**：8765 被占时自动顺延至 8766-8775。
- **采集失败**：确认微信已登录、版本受支持、未迁移数据目录；失败信息会原样展示，旧快照不受影响。
- **图片未解码**：多因附件已被清理或 kvcomm 密钥缺失；导出会以占位行标注原因。
- **更新上游**：替换 `vendor/scripts/` 并在 `vendor/UPSTREAM.txt` 记录 commit，重新 build。

## 隐私红线

- 明文快照仅存于 `%LOCALAPPDATA%\YichenWeChatVault\`；密钥不落盘
- 界面不显示 wxid/微信号；程序不联网
- 导出的 docx 含聊天正文，自行妥善保存

## 开发与测试

    cd wechat-vault-app
    python3 -m pytest tests/ -v      # Mac 可跑全部单测
    python3 app/server.py            # Mac 上启动（无微信数据时用于 UI 冒烟）

CI 工作流位于 `.github/workflows/ci.yml`；因本仓库工作流根目录在仓库顶层，
启用时将其复制/移动到仓库根 `.github/workflows/`（paths 已按 wechat-vault-app/** 过滤）。

## 目录结构

见 `docs/superpowers/specs/2026-12-09-wechat-vault-app-design.md` 与
`docs/superpowers/plans/2026-12-09-wechat-vault-app.md`。
