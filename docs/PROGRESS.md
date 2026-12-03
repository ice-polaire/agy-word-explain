# 开发进度与里程碑 (`agy-word-explain`)

## 里程碑状态

| 里程碑 | 内容 | 状态 | 验证方式 |
| :--- | :--- | :--- | :--- |
| **M1** | Git 仓库初始化 + 项目骨架 + Python 3.12 环境与依赖定义 | `DONE` | 核心依赖导入检查 |
| **M2** | 配置管理 (`config.py`)、Prompt (`prompts.py`)、AGY 零 CLI 客户端 (`agy_client.py`)、Markdown 渲染 (`markdown_render.py`) | `DONE` | 单元测试 |
| **M3** | Windows 全局鼠标钩子与快捷键 (`win32_hook.py`)、UIA/剪贴板混合全场景取词 (`text_capture.py`) | `DONE` | 手势与取词单元测试 |
| **M4** | PySide6 悬浮工具条、解释卡片、设置窗、系统托盘、协调器与 Sidecar 入口 | `DONE` | Qt Offscreen UI 冒烟测试 |
| **M5** | AGY 插件清单 (`plugin.json`)、图标、Skill、模板与部署/卸载脚本 (`install.ps1` / `uninstall.ps1`) | `DONE` | 包校验与临时目录部署测试 |
| **M6** | 全量自动化测试与原生 Stdio MCP (`mcp_config.json` + `run_mcp_server.py`) 自动托管后台服务 | `DONE` | `pytest -v` |
| **M7** | Gemini 模型与思考强度自由切换、静默后台模式、关闭卡片自动删除临时会话、LaTeX 公式渲染、PyInstaller 免 Python 打包与 CI/Release 工作流 | `DONE` | `pytest -v` |

## 常用开发命令

```powershell
# 运行全量测试
pytest -v

# 构建免 Python 独立 Windows 压缩包
.\scripts\build_release.ps1 -PythonExe python
```
