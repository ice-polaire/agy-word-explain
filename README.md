# AGY Word Explain (`agy-word-explain`)

一款面向 Windows 桌面端的 **全局划词解释 Antigravity（AGY）插件**。

- **零 CLI / 零额外登录 / 零 API Key**：打包为原生 AGY Plugin，结合原生 Sidecar（`sidecars/word-explain-daemon/sidecar.json`，AGY `2.40+` 默认托管后台进程）与 Stdio MCP Server（`word_explain_status` / `word_explain_toggle`，并在旧版本 AGY 环境下自动兼容回退为 MCP 托管）。只需在 AGY 中保持插件开启，每次启动 **Google Antigravity 2.0 桌面端**就会自动无黑框拉起划词服务，直接复用当前 AGY 桌面端登录态与模型配额。
- **全场景软件与浏览器取词**：默认无应用黑名单，支持**拖选、双击、三击、Shift+点击**以及全局快捷键 **`Alt+E`**，在浏览器、PDF、Office/WPS、编辑器、终端、聊天软件等桌面软件中均可稳定取词（UI Automation 优先 + 剪贴板多格式快照备份还原回退）。
- **轻量专注的悬浮交互**：
  - 无焦点圆角悬浮工具条（解释 / 翻译 / 总结 / 代码解析 / 自定义按钮 / 一键复制原文 / 快速设置），优先显示在选区下方避免遮挡目标软件自带菜单，且连续 2 秒无鼠标悬停自动隐藏；
  - 可拖拽调整大小的结果卡片，支持 **Markdown 排版、Pygments 代码高亮与 LaTeX 数学公式渲染**（行内 `$...$` / `\(...\)` 与块级 `$$...$$` / `\[...\]`）；
  - 卡片顶部自由切换 **Gemini 模型**（`flash_lite` / `flash` / `pro` / `gemini-4-*` / 自定义 ID）与 **思考强度**（低 / 中 / 高 / 极），支持多轮追问与图钉置顶；
  - 默认**静默后台运行**（不占系统托盘图标，可在设置开启），关闭临时卡片默认自动清理临时会话（不占磁盘、不污染 AGY 侧栏），需要时可一键「保留到 AGY」。

> 📚 详细文档：[系统架构设计](docs/ARCHITECTURE.md) · [开发与调试指南](docs/DEVELOPMENT.md) · [开发里程碑](docs/PROGRESS.md)

---

## 快速安装

插件同时支持 **免装 Python 的独立安装包** 与 **开发者源码安装** 两种方式。

### 方式一：独立安装包（推荐普通用户，免装 Python）

1. 前往仓库 **Releases** 页面下载最新 `agy-word-explain-windows-x64.zip` 并解压到任意本地目录；
2. 双击目录内的 `install.bat`（或右键在 PowerShell 中运行 `.\scripts\install.ps1`），脚本会自动将可执行文件、清单与配置部署到 `~/.gemini/config/plugins/agy-word-explain/`；
3. 重启一次 **Google Antigravity 2.0 桌面端**，在插件管理页面确认 `agy-word-explain` 已开启即可使用。

> 卸载时运行包内的 `uninstall.bat`（或 `.\scripts\uninstall.ps1`）。

### 方式二：源码安装（支持 `venv` 或 Conda，适合开发者）

#### 1. 准备 Python 3.12+ 环境

使用标准 `venv`：

```powershell
git clone <your-repo-url> agy-word-explain
cd agy-word-explain

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

或使用 Conda：

```powershell
conda env create -f environment.yml
conda activate agy-word-explain
```

#### 2. 部署插件到 Antigravity

安装脚本会自动识别项目根目录的 `.venv` / `venv` 或名为 `agy-word-explain` 的 Conda 环境：

```powershell
.\scripts\install.ps1 -CopySource
```

- 如果当前正在仓库目录直接调试开发，可省略 `-CopySource` 直接指向仓库源码；
- 也可通过 `-PythonPath <path\to\python.exe>` 手动指定任意解释器。

---

## 常用操作与快捷键

| 操作 | 说明 |
| :--- | :--- |
| **鼠标划词 / 双击 / 三击 / Shift+点击** | 在浏览器或桌面软件选中文字后，优先在下方弹出无焦点悬浮工具条（不遮挡上方自带菜单，连续 2 秒无鼠标悬停自动隐藏） |
| **`Alt+E`**（可在设置中自定义） | 抓取当前选区并直接弹出解释卡片 |
| **模型与思考强度切换** | 卡片顶部下拉选择 Gemini 模型或自定义 ID，点击 `低 / 中 / 高 / 极` 调整思考强度 |
| **保留到 AGY** | 取消临时会话自动删除并加星，在 AGY 左侧对话列表长期保留 |
| **📌 置顶** | 开启后卡片常驻顶层，点击外部或按 `Esc` 不再自动关闭 |
| **⚙ 设置** | 管理常规选项、划词技能提示词模板、应用黑名单、清理策略与诊断状态 |

---

## 本地构建独立安装包与测试

```powershell
# 运行全部自动化测试（需要 pytest）
pytest -v

# 使用 PyInstaller 打包免 Python 发布压缩包（输出到 dist/agy-word-explain-windows-x64.zip）
pip install pyinstaller
.\scripts\build_release.ps1 -PythonExe python
```

推送版本标签（如 `v0.1.0`）时，GitHub Actions（[release.yml](.github/workflows/release.yml)）会自动运行测试并构建上传 Windows 独立安装包。

---

## 常见问题

1. **某些极少数软件划词后没有取到文本？**
   - 若目标软件以**管理员权限**运行而 AGY 以普通用户权限运行，受 Windows UIPI 安全隔离限制无法向高权限窗口读取选区或注入按键；可先普通 `Ctrl+C` 或在普通权限窗口使用。
2. **为什么升级 Antigravity 到 `2.40+` 后旧版本插件会提示未连接？**
   - 从 Antigravity `hub-2.40.0` 起，Stdio MCP 子进程不再自动注入 `ANTIGRAVITY_LS_ADDRESS` 与 `ANTIGRAVITY_CSRF_TOKEN`；插件检测到 MCP 缺失会话凭据时会自动将后台守护权交还给 AGY 原生 Sidecar（`agy-word-explain/word-explain-daemon`），避免互斥锁抢占。升级插件代码后完全重启一次 Antigravity 桌面端即可恢复。
3. **如何清理以前遗留的临时划词会话？**
   - 在悬浮工具条或卡片打开 `⚙ 设置 → 常规 → 临时会话处理方式`，确认选择 `关闭卡片时自动删除（零存储占用）`，并点击旁边的「清理旧临时会话」按钮即可。
4. **如何卸载本机插件？**
   ```powershell
   .\scripts\uninstall.ps1
   ```
