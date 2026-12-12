# 系统架构设计 (`ARCHITECTURE.md`)

本文档说明 `agy-word-explain` 的核心架构、AGY 桌面端零 CLI 集成协议、Windows 全场景取词机制以及 PySide6 多线程信号边界。

---

## 1. 总体架构图

```mermaid
flowchart TB
    subgraph AGY["Google Antigravity 2.0 桌面端"]
        SM["Plugin & Stdio MCP Manager"]
        LS["Local Language Server<br/>(product.v1.ConversationService)"]
        TR["~/.gemini/antigravity/brain/<conv_id>/.system_generated/logs/<br/>transcript.jsonl & transcript_full.jsonl"]
    end

    subgraph MCP["Stdio MCP 托管层 (run_mcp_server.py / agy-word-explain-mcp.exe)"]
        SRV["McpStdioServer<br/>word_explain_status / word_explain_toggle"]
        SUP["GuiDaemonSupervisor<br/>自动拉起并看护 PySide6 进程"]
    end

    subgraph Daemon["GUI 守护进程 (run_sidecar.py / agy-word-explain-daemon.exe)"]
        HK["Win32GlobalInputMonitor<br/>WH_MOUSE_LL + RegisterHotKey"]
        DET["SelectionGestureDetector<br/>拖选 / 双击 / 三击 / Shift+点击"]
        CAP["SelectionCaptureEngine<br/>UI Automation 优先 → 安全剪贴板回退"]
        APP["WordExplainApp (Qt 主线程调度器)"]
        TB["FloatingToolbar<br/>WS_EX_NOACTIVATE 无焦点悬浮条"]
        POP["ExplanationPopup<br/>Markdown + LaTeX 公式 + 模型/思考切换 + 多轮追问"]
        CLI["AgyConversationClient<br/>Connect HTTP+JSON 客户端"]
    end

    SM -- "启动插件时自动拉起 + 注入环境变量" --> MCP
    SUP -- "CREATE_NO_WINDOW 透传环境变量启动" --> Daemon
    HK --> DET
    DET -- "QueuedConnection Signal" --> APP
    APP -- "Worker 线程 + capture_gen 防抖" --> CAP
    CAP -- "非空选区文本" --> TB
    TB -- "点击 解释/翻译/总结/代码/自定义" --> POP
    POP -- "AgyWorker (QThread)" --> CLI
    CLI -- "CreateConversation / GetConversation / UpdateConversation / DeleteConversation" --> LS
    LS -- "落盘" --> TR
    CLI -- "解析最新 PLANNER_RESPONSE + 临时会话生命周期管理" --> TR
    CLI -- "markdown_render + math_render" --> POP
```

---

## 2. AGY 桌面端零 CLI 集成机制

为了实现“**启动 AGY 桌面端即用，无需安装或登录 `agy` CLI，也无需手开额外后台面板**”，插件采用 Antigravity 官方原生 **Plugin + Native Sidecar (`sidecars/word-explain-daemon/sidecar.json`) + Stdio MCP Server (`mcp_config.json`) + ConversationService** 组合：

1. **自动拉起、双生命周期兼容与运行态透传**：
   - `install.ps1` 将 `plugin.json`、`assets/`、`skills/`、渲染后的 `mcp_config.json` 与 `sidecars/word-explain-daemon/sidecar.json` 部署到 `~/.gemini/config/plugins/agy-word-explain/`。
   - **AGY `hub-2.40.0+` 原生 Sidecar 模式（默认）**：`run_mcp_server.py` 启动前通过 `should_start_gui_supervisor()` 检查环境；当 MCP 进程未注入 `ANTIGRAVITY_LS_ADDRESS` / `ANTIGRAVITY_CSRF_TOKEN` 时，主动放弃拉起无凭据守护进程（避免抢占 `Local\AgyWordExplain_SingleInstance_Mutex`），改由 AGY 原生 Sidecar 托管 `run_sidecar.py` / `agy-word-explain-daemon.exe` 并自动注入会话凭据。`run_sidecar.py` 会向 `daemon_status.json` 原子写入脱敏运行态（PID、`launch_source`、`agy_status`，绝不落盘 CSRF token），供 MCP 工具 `word_explain_status` 实时查询，退出时按 `expected_pid` 清理。
   - **旧版本 AGY 兼容模式（`--force-gui` 或 MCP 已注入凭据）**：`GuiDaemonSupervisor` 继续自动拉起并看护同目录 `agy-word-explain-daemon.exe`（独立二进制模式）或通过 `pythonw.exe` 启动 `scripts/run_sidecar.py`（源码模式）。
   - 两种运行方式均自动继承 AGY 注入的环境变量：`ANTIGRAVITY_LS_ADDRESS`、`ANTIGRAVITY_CSRF_TOKEN`、`ANTIGRAVITY_APP_DATA_DIR`、`ANTIGRAVITY_PROJECT_ID`（可选）。
2. **请求、临时会话清理与回复时序**：

```mermaid
sequenceDiagram
    participant U as 用户 / 外部应用
    participant UI as PySide6 浮窗
    participant C as AgyConversationClient
    participant LS as AGY ConversationService
    participant FS as transcript.jsonl

    U->>UI: 划词并点击“解释”
    UI->>C: ask(prompt, model="flash", cleanup_mode="delete")
    C->>LS: POST /CreateConversation (tags=["word-explain"])
    LS-->>C: conversation.id
    loop 250ms ~ 600ms 退避轮询
        C->>LS: POST /GetConversation
        C->>FS: 检查最后一个 status=DONE 的 PLANNER_RESPONSE
    end
    alt truncated_fields 包含 "content"
        C->>FS: 按 step_index 读取 transcript_full.jsonl 完整正文
    end
    opt cleanup_mode 为 "delete" 或 "archive"
        C->>LS: POST /UpdateConversation (annotations.archived=true)
    end
    C-->>UI: 返回 AgyReply(conversation_id, content)
    opt 用户关闭卡片且未点击“保留到 AGY”(delete 模式)
        UI->>LS: POST /DeleteConversation
    end
```

3. **单步快答约束（`prompts.py`）**：
   - 每次发送给 `CreateConversation` 的 Prompt 均前置 `FAST_DIRECT_GUARD`，明确禁止模型调用文件读写、终端或搜索工具，使其在单步内完成生成。
4. **安全隔离**：
   - 所有代码与日志绝不打印、落盘或暴露 `ANTIGRAVITY_CSRF_TOKEN` 明文，诊断面板仅展示 `ANTIGRAVITY_LS_ADDRESS` 连通状态。

---

## 3. Windows 全场景划词触发与混合取词

### 3.1 低级鼠标钩子与防误触（`win32_hook.py`）

- 钩子回调 `_low_level_mouse_proc` 安装在独立 Win32 消息线程上，**内部严禁执行任何阻塞 I/O 或 COM 调用**，仅向有界 `queue.Queue` 投递 `(msg_id, x, y, monotonic_ts, shift_held)` 并立即 `CallNextHookEx`，避免触发 Windows 超时摘钩。
- 工作线程过滤掉自身进程窗口（`GetWindowThreadProcessId == os.getpid()`）和已注入事件（`LLMHF_INJECTED`），再交由纯状态机 `SelectionGestureDetector` 判定 4 类选词手势：
  1. **拖选（`drag`）**：位移 ≥ 6px、持续 30ms–10s，且按下与抬起时前台窗口 `GetWindowRect` 一致（自动过滤拖标题栏移动窗口或缩放边框）。
  2. **双击（`double_click`）**：系统 `GetDoubleClickTime()` 内同一位置（≤ 6px）连续两次快速点击。
  3. **三击（`triple_click`）**：第三次连续点击（兼容浏览器/PDF/编辑器三击选整段）。
  4. **`Shift+点击`（`shift_click`）**：按住 `Shift` 点击完成扩选。

### 3.2 混合取词引擎（`text_capture.py`）

1. **稳定等待**：鼠标释放后等待稳定窗口期，让浏览器、PDF、Electron 等软件先提交选区。
2. **第一层 — UI Automation**：通过 `comtypes` 调用系统 `UIAutomationCore.dll`，读取焦点元素的 `UIA_TextPatternId` → `GetSelection()`，对 Chrome/Edge、Word、VS Code、Windows Terminal 等可零副作用直接读取选区。
3. **第二层 — 安全剪贴板兜底**：针对 PDF 阅读器、老旧 Win32 控件或未暴露 TextPattern 的界面：
   - 等待或释放残留 `Shift`/`Alt`/`Win` 修饰键，确保 `SendInput` 发送纯净 `Ctrl+C`；
   - 备份当前剪贴板多格式内容（文本、图像 DIB、文件列表 HDROP、注册 HTML/RTF 格式，单格式上限 10MB）并记录 `GetClipboardSequenceNumber()`；
   - 以 15ms 步进轮询剪贴板序列号（上限 300ms）：**若序列号未变化**说明未选中任何文字，直接返回 `None`；**若变化**则读取 `CF_UNICODETEXT` 并立即恢复原有剪贴板。

---

## 4. PySide6 线程模型、无焦点浮窗与公式渲染

- **跨线程边界**：Win32 Hook 线程、取词工作线程与 `AgyWorker(QThread)` 均通过 Qt `QueuedConnection` Signal 向主 GUI 线程发送消息，严禁在子线程操作 `QWidget`。
- **防并发竞态**：`WordExplainApp._capture_gen` 单调递增令牌确保快速连续划词时旧的异步取词结果自动丢弃；`AgyWorker` 通过 `_request_id` 与 `threading.Event` 实现即时取消。
- **不抢焦点悬浮条**：`FloatingToolbar` 同时设置 Qt `WindowDoesNotAcceptFocus`、`WA_ShowWithoutActivating` 与 Win32 扩展窗口样式 `WS_EX_NOACTIVATE`，弹出时目标软件选区高亮完整保留。
- **公式与富文本渲染（`math_render.py` + `markdown_render.py`）**：在不引入重型浏览器内核的前提下，于 Markdown 解析前隔离保护 LaTeX 公式并转换为 `QTextDocument` 友好的 `Cambria Math` 富文本与无边框对齐排版表，同时「复制结果」保留原始 Markdown/LaTeX。
