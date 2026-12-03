---
name: word-explain-config
description: Manage configuration, custom prompt actions, app blacklist, and logs for the agy-word-explain Windows word-selection plugin. Activate when the user asks to customize toolbar buttons, prompts, hotkeys, themes, blacklist apps, or troubleshoot agy-word-explain.
---

# AGY 划词解释配置管理指南

本技能帮助你在对话中直接帮用户修改 `agy-word-explain` 的运行配置或排查后台服务状态。

## 1. 配置文件与日志位置

- **用户配置文件**：`~/.gemini/antigravity/agy-word-explain/config.json`（若设置了 `ANTIGRAVITY_APP_DATA_DIR`，则位于 `$ANTIGRAVITY_APP_DATA_DIR/agy-word-explain/config.json`）。
- **Sidecar 运行日志**：`~/.gemini/antigravity/agy-word-explain/logs/sidecar.log`。
- **MCP 运行日志**：`~/.gemini/antigravity/agy-word-explain/logs/mcp.log`。

## 2. 核心配置字段说明

```json
{
  "enabled": true,
  "auto_popup": true,
  "hotkey": "Alt+E",
  "default_model": "flash",
  "custom_model_id": "",
  "conversation_cleanup": "delete",
  "show_tray_icon": false,
  "theme": "light",
  "blacklist": [],
  "min_chars_cjk": 1,
  "min_chars_ascii": 2,
  "max_chars": 6000,
  "actions": [
    {
      "id": "explain",
      "label": "解释",
      "icon": "💡",
      "prompt": "请解释以下内容：\n\n{{text}}",
      "enabled": true
    }
  ]
}
```

- `default_model` 可选预设：`"flash_lite"`、`"flash"`、`"pro"`、`"gemini-4-hydrogen"`、`"gemini-4-neon"`、`"gemini-4-carbon"`（可附带思考后缀如 `"-low"` / `"-medium"` / `"-high"` / `"-extra"`），或任意自定义模型 ID。
- `conversation_cleanup` 可选值：`"delete"`（关闭卡片自动删除临时会话，推荐）、`"archive"`（仅归档）、`"keep"`（保留）。
- `show_tray_icon`：`false` 为默认静默后台运行，`true` 在托盘显示图标。
- `theme` 可选值：`"light"`、`"dark"`。
- `blacklist`：小写进程名数组（例如 `["photoshop.exe"]`），默认为空 `[]`。
- `actions[].prompt`：必须使用 `{{text}}` 作为划选文本占位符。

## 3. 修改与排查规则

1. 修改 `config.json` 前先读取原文件；若文件尚不存在，先写入完整的默认结构再修改。
2. 禁止在任何输出或日志中读取、打印或写入 `ANTIGRAVITY_CSRF_TOKEN` 等凭据。
3. 修改 `actions`、`blacklist` 或 `theme` 后，提示用户可在悬浮条点击 `⚙` 打开设置保存或重启后台服务生效；对于新增技能，务必确保每个 `id` 唯一且包含 `{{text}}`。
