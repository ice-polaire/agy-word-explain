"""Markdown-to-HTML rendering with Pygments syntax highlighting for light/dark themes."""

from __future__ import annotations

import markdown

from .math_render import extract_math_placeholders, inject_math_html


def render_markdown_html(md_text: str, theme: str = "light") -> str:
    """Convert Markdown text into styled HTML suitable for QTextBrowser."""
    is_dark = theme == "dark"
    pygments_style = "monokai" if is_dark else "default"

    protected_md, math_placeholders = extract_math_placeholders(md_text or "")

    body_html = markdown.markdown(
        protected_md,
        extensions=[
            "fenced_code",
            "tables",
            "nl2br",
            "sane_lists",
            "codehilite",
        ],
        extension_configs={
            "codehilite": {
                "noclasses": True,
                "pygments_style": pygments_style,
                "guess_lang": False,
            }
        },
    )
    body_html = inject_math_html(body_html, math_placeholders, is_dark=is_dark)

    bg_color = "#23262D" if is_dark else "#FFFFFF"
    text_color = "#E6EDF3" if is_dark else "#1F2328"
    muted_color = "#AEB7C4" if is_dark else "#57606A"
    code_bg = "#1E222A" if is_dark else "#F4F6F9"
    border_color = "#30363D" if is_dark else "#D8DEE4"
    link_color = "#58A6FF" if is_dark else "#1677FF"
    quote_bg = "#1C2128" if is_dark else "#F6F8FA"

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  body {{
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13.5px;
    line-height: 1.65;
    background-color: {bg_color};
    color: {text_color};
    margin: 0;
    padding: 0;
  }}
  div, p, li, h1, h2, h3, h4, td, th {{
    color: {text_color};
  }}
  h1, h2, h3, h4 {{
    margin-top: 10px;
    margin-bottom: 6px;
    font-weight: 600;
  }}
  h1 {{ font-size: 17px; }}
  h2 {{ font-size: 15.5px; }}
  h3 {{ font-size: 14.5px; }}
  p {{ margin: 6px 0; }}
  ul, ol {{ margin: 6px 0; padding-left: 20px; }}
  li {{ margin: 3px 0; }}
  a {{ color: {link_color}; text-decoration: none; }}
  code {{
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 12.5px;
    background-color: {code_bg};
    color: {text_color};
    padding: 1px 4px;
    border-radius: 4px;
  }}
  pre {{
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 12.5px;
    background-color: {code_bg};
    color: {text_color};
    border: 1px solid {border_color};
    border-radius: 6px;
    padding: 8px 10px;
    margin: 8px 0;
    white-space: pre-wrap;
  }}
  pre code {{
    background: transparent;
    padding: 0;
  }}
  blockquote {{
    margin: 8px 0;
    padding: 6px 10px;
    border-left: 3px solid {link_color};
    background-color: {quote_bg};
    color: {muted_color};
  }}
  table {{
    border-collapse: collapse;
    margin: 8px 0;
    width: 100%;
  }}
  th, td {{
    border: 1px solid {border_color};
    padding: 5px 8px;
    text-align: left;
  }}
  th {{
    background-color: {code_bg};
    font-weight: 600;
  }}
  .math-inline {{
    font-family: "Cambria Math", "Cambria", "Times New Roman", serif;
    font-size: 14.5px;
    color: {text_color};
  }}
</style>
</head>
<body>{body_html}</body>
</html>"""
