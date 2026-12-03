# 开发与调试指南 (`DEVELOPMENT.md`)

本文档面向参与维护或二次开发 `agy-word-explain` 的开发者。

---

## 1. 本地开发环境搭建

确保已安装 **Python 3.12+** 与 **Git**。你可以选择标准 `venv` 或 **Conda**：

### 使用标准 `venv`

```powershell
git clone <your-repo-url> agy-word-explain
cd agy-word-explain

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest
```

### 使用 Conda

```powershell
git clone <your-repo-url> agy-word-explain
cd agy-word-explain

conda create -n agy-word-explain python=3.12 -y
conda activate agy-word-explain
pip install -r requirements.txt pytest
```

---

## 2. 目录与模块职责速查

| 路径 | 职责 |
| :--- | :--- |
| `plugin.json` | Antigravity 原生插件清单（仅使用官方允许的顶级字段） |
| `assets/logo.svg` | 128×128 高对比度矢量图标 |
| `skills/word-explain-config/SKILL.md` | 让用户可在 AGY 对话中直接管理划词技能与黑名单 |
| `mcp_config.template.json` | Stdio MCP 模板，安装时渲染为 `mcp_config.json` 供 AGY 自动拉起 |
| `sidecars/word-explain-daemon/sidecar.template.json` | 兼容保留的 Sidecar 模板，安装时渲染实际路径 |
| `scripts/install.ps1` / `uninstall.ps1` | 插件部署与卸载脚本（自动支持独立 `.exe` 与 Python 源码两种模式） |
| `scripts/agy_word_explain.spec` / `build_release.ps1` | PyInstaller 共享运行时双可执行文件打包配置与 Release Zip 构建脚本 |
| `scripts/run_mcp_server.py` | AGY 自动拉起的 Stdio MCP 入口（看护 GUI 进程并暴露 MCP 工具） |
| `scripts/run_sidecar.py` | GUI 后台守护进程入口（Win32 单实例互斥锁 + 滚动日志） |
| `src/agy_word_explain/mcp_server.py` | JSON-RPC 2.0 Stdio MCP 服务与 `GuiDaemonSupervisor` |
| `src/agy_word_explain/config.py` | `AppConfig` / `ActionItem` 读写、Gemini 模型与思考强度解析、黑名单匹配 |
| `src/agy_word_explain/prompts.py` | 单步直答系统约束、`{{text}}` 渲染、多轮追问上下文拼装 |
| `src/agy_word_explain/agy_client.py` | `ConversationService` 客户端、`transcript.jsonl` 解析与旧临时会话清理 |
| `src/agy_word_explain/math_render.py` | 纯 Python LaTeX 数学公式提取、AST 解析与 Qt 友好 HTML 渲染 |
| `src/agy_word_explain/markdown_render.py` | Markdown + Pygments 代码高亮 + LaTeX 公式 HTML 渲染 |
| `src/agy_word_explain/win32_hook.py` | `WH_MOUSE_LL` 钩子、`RegisterHotKey` 与 `SelectionGestureDetector` |
| `src/agy_word_explain/text_capture.py` | UIA + 安全剪贴板多格式快照兜底取词 |
| `src/agy_word_explain/app.py` | Qt 主调度器与 `AgyWorker` |
| `src/agy_word_explain/ui/` | `theme.py` / `toolbar.py` / `popup.py` / `settings_dialog.py` / `tray.py` |

---

## 3. 用户配置 Schema (`config.json`)

默认保存路径：`~/.gemini/antigravity/agy-word-explain/config.json`

| 字段 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `enabled` | `bool` | `true` | 插件总开关 |
| `auto_popup` | `bool` | `true` | 鼠标划词后是否自动弹出迷你工具条 |
| `hotkey` | `str` | `"Alt+E"` | 全局快捷键（直接捕获并弹窗解释） |
| `default_model` | `str` | `"flash"` | 默认模型与思考档位（如 `flash`、`pro-high` 或自定义 ID） |
| `custom_model_id` | `str` | `""` | 自定义 Gemini 模型 ID（可选） |
| `conversation_cleanup` | `str` | `"delete"` | 临时会话清理策略：`delete` / `archive` / `keep` |
| `show_tray_icon` | `bool` | `false` | 是否显示系统托盘图标（默认静默后台运行） |
| `theme` | `str` | `"light"` | 界面主题：`light` / `dark` |
| `blacklist` | `list[str]` | `[]` | 禁用自动弹窗的进程名（默认空，全应用可用） |
| `min_chars_cjk` | `int` | `1` | 含中日韩字符时的最小触发字数 |
| `min_chars_ascii` | `int` | `2` | 纯英文/符号时的最小触发字数 |
| `max_chars` | `int` | `6000` | 单次发送给模型前截断保护上限 |
| `actions` | `list[ActionItem]` | 4 个默认技能 | 工具条快捷按钮列表，支持自定义 `{{text}}` 模板 |

---

## 4. 调试与联调方式

### 4.1 独立 UI / 钩子调试（不依赖 AGY 桌面端启动）

在已激活的 Python 环境中运行入口即可在桌面测试鼠标钩子、取词、悬浮条与设置界面（未检测到 AGY 环境变量时会提示“未检测到 AGY 桌面端会话”，不会崩溃）：

```powershell
python scripts\run_sidecar.py
```

如需仅调试界面而不挂全局钩子，可传 `--no-hooks`：

```powershell
python scripts\run_sidecar.py --no-hooks
```

### 4.2 查看运行日志

Sidecar 与 MCP 日志默认写入：
- `%USERPROFILE%\.gemini\antigravity\agy-word-explain\logs\sidecar.log`
- `%USERPROFILE%\.gemini\antigravity\agy-word-explain\logs\mcp.log`

（也可用环境变量 `AGY_WORD_EXPLAIN_LOG_DIR` 指定临时目录）。日志只记录环境变量是否存在，**绝不会记录 CSRF Token**。

### 4.3 运行自动化测试

```powershell
pytest -v
```

- `test_agy_client.py` 使用本地 `ThreadingHTTPServer` 模拟 `ConversationService` 与 `transcript.jsonl`/`transcript_full.jsonl`；
- `test_ui_smoke.py` 在 `QT_QPA_PLATFORM=offscreen` 下运行，无需物理显示器即可验证 UI；
- `test_plugin_package.py` 在临时目录 (`tmp_path`) 验证源码模式与独立二进制模式下的 `install.ps1` / `uninstall.ps1`，不污染本机真实目录。

---

## 5. 二次开发与扩展指南

1. **新增内置默认技能**：编辑 `src/agy_word_explain/config.py` 中的 `default_actions()`；普通用户可直接在「设置 → 划词技能」添加或修改 `config.json`。
2. **自定义主题色板**：修改 `src/agy_word_explain/ui/theme.py` 中的 `LIGHT_PALETTE` / `DARK_PALETTE` 及 `src/agy_word_explain/markdown_render.py` / `math_render.py` 中的对应样式。
3. **打包独立 Release**：安装 `pyinstaller` 后执行 `.\scripts\build_release.ps1`，或直接推送 `v*` 标签由 `.github/workflows/release.yml` 自动构建发布。
