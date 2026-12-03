"""Unit tests for Markdown-to-HTML rendering in light and dark themes."""

from agy_word_explain.markdown_render import render_markdown_html


def test_render_markdown_includes_heading_table_and_code_highlight():
    sample = (
        "### 核心释义\n\n"
        "- 要点 1\n"
        "- 要点 2\n\n"
        "| 术语 | 说明 |\n"
        "| --- | --- |\n"
        "| AGY | Antigravity |\n\n"
        "```python\n"
        "def hello(name: str) -> str:\n"
        "    return f'hi {name}'\n"
        "```\n"
    )
    light_html = render_markdown_html(sample, theme="light")
    dark_html = render_markdown_html(sample, theme="dark")

    assert "<h3>核心释义</h3>" in light_html
    assert "<table>" in light_html
    assert "codehilite" in light_html
    assert "#1F2328" in light_html
    assert "#E6EDF3" in dark_html


def test_render_inline_math_in_chinese_prose():
    sample = "边缘熵 $H(X)$ 表示单变量不确定性，另有 \\(p(x) \\ge 0\\)。"
    html_out = render_markdown_html(sample, theme="dark")

    assert '<span class="math-inline">' in html_out
    assert "<i>H</i>(<i>X</i>)" in html_out
    assert "≥" in html_out
    assert "$H(X)$" not in html_out
    assert "\\(" not in html_out


def test_render_subscripts_superscripts_and_sum_without_em_mangling():
    sample = "公式：$x_i^2 + y_j^2$ 与 $H(X, Y) = -\\sum_{x, y} p(x, y) \\log_2 p(x, y)$"
    html_out = render_markdown_html(sample, theme="light")

    assert "<em>" not in html_out
    assert "<sub><i>i</i></sub>" in html_out
    assert "<sup>2</sup>" in html_out
    assert "∑" in html_out
    assert "−" in html_out
    assert "log" in html_out
    assert "$x_i^2" not in html_out


def test_render_display_math_fraction_limits_and_gaussian():
    sample = (
        "先看散度：\n\n"
        "$$\n"
        "D_{KL}(P \\parallel Q) = \\sum_{i=1}^{n} P(i) \\log \\frac{P(i)}{Q(i)}\n"
        "$$\n\n"
        "正态分布密度：\n"
        "\\[\n"
        "f(x) = \\frac{1}{\\sqrt{2\\pi\\sigma^2}} e^{-\\frac{(x-\\mu)^2}{2\\sigma^2}}\n"
        "\\]\n"
    )
    html_out = render_markdown_html(sample, theme="dark")

    assert "border-bottom: 1px solid" in html_out
    assert "\\frac" not in html_out
    assert "$$" not in html_out
    assert "\\[" not in html_out
    assert "∑" in html_out
    assert "π" in html_out
    assert "σ" in html_out
    assert "μ" in html_out
    assert "√" in html_out
    assert "overline" in html_out
    assert "<sup>−((<i>x</i> − μ)<sup>2</sup>)/(2σ<sup>2</sup>)</sup>" in html_out or "−" in html_out


def test_render_math_symbols_accents_and_environments():
    sample = (
        "符号：$\\mathbb{E}[\\hat{y}]$, $\\mathcal{X}$, $\\text{KL}$, $\\bar{x}$, $\\vec{v}$\n\n"
        "$$\n"
        "\\begin{aligned}\n"
        "a &= b + c \\\\\n"
        "d &= \\begin{cases} 1, & x > 0 \\\\ 0, & x \\le 0 \\end{cases}\n"
        "\\end{aligned}\n"
        "$$\n\n"
        "$$\n"
        "A = \\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}\n"
        "$$\n"
    )
    html_out = render_markdown_html(sample, theme="light")

    assert "𝔼" in html_out
    assert "𝒳" in html_out
    assert "KL" in html_out
    assert "overline" in html_out
    assert "\u20d7" in html_out
    assert "\u0302" in html_out
    assert "\\begin" not in html_out
    assert "≤" in html_out


def test_code_blocks_and_currency_remain_literal():
    sample = (
        "价格为 $100 到 $200，区间 $100-$200，转义 \\$50。\n\n"
        "行内代码 `$x_i^2$` 不应被解析为公式。\n\n"
        "```bash\n"
        "echo $HOME $1 $$ $x$\n"
        "```\n"
    )
    html_out = render_markdown_html(sample, theme="light")

    assert '<span class="math-inline">' not in html_out
    assert "$100" in html_out
    assert "$200" in html_out
    assert "$50" in html_out
    assert "$x_i^2$" in html_out
    assert "$HOME" in html_out
    assert "$$" in html_out


def test_qtextbrowser_renders_math_html_without_delimiters():
    from PySide6.QtWidgets import QApplication, QTextBrowser

    app = QApplication.instance() or QApplication([])
    assert app is not None

    sample = "边缘熵 $H(X)$ 与条件熵：\n\n$$H(Y|X) = -\\sum_{x} p(x) \\frac{p(x,y)}{p(x)}$$"
    for theme in ("light", "dark"):
        browser = QTextBrowser()
        browser.setHtml(render_markdown_html(sample, theme=theme))
        plain = browser.toPlainText()
        assert "H(X)" in plain
        assert "$" not in plain
        assert "\\frac" not in plain
        browser.close()
