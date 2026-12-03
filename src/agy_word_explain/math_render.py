"""Pure-Python LaTeX math extractor, parser, and Qt QTextDocument-friendly HTML renderer."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

# Uppercase alphanumeric sentinel tokens cannot be mangled by Markdown emphasis/code rules.
_INLINE_PREFIX = "AGYMATHINLINE"
_BLOCK_PREFIX = "AGYMATHBLOCK"
_TOKEN_SUFFIX = "END"

_MATH_FONT_FAMILY = "'Cambria Math', 'Cambria', 'Times New Roman', serif"

# Unicode Double-Struck A-Z (\mathbb)
_BLACKBOARD_MAP: dict[str, str] = {
    "A": "𝔸", "B": "𝔹", "C": "ℂ", "D": "𝔻", "E": "𝔼", "F": "𝔽", "G": "𝔾",
    "H": "ℍ", "I": "𝕀", "J": "𝕁", "K": "𝕂", "L": "𝕃", "M": "𝕄", "N": "ℕ",
    "O": "𝕆", "P": "ℙ", "Q": "ℚ", "R": "ℝ", "S": "𝕊", "T": "𝕋", "U": "𝕌",
    "V": "𝕍", "W": "𝕎", "X": "𝕏", "Y": "𝕐", "Z": "ℤ",
}

# Unicode Mathematical Script A-Z (\mathcal)
_CAL_MAP: dict[str, str] = {
    "A": "𝒜", "B": "ℬ", "C": "𝒞", "D": "𝒟", "E": "ℰ", "F": "ℱ", "G": "𝒢",
    "H": "ℋ", "I": "ℐ", "J": "𝒥", "K": "𝒦", "L": "ℒ", "M": "ℳ", "N": "𝒩",
    "O": "𝒪", "P": "𝒫", "Q": "𝒬", "R": "ℛ", "S": "𝒮", "T": "𝒯", "U": "𝒰",
    "V": "𝒱", "W": "𝒲", "X": "𝒳", "Y": "𝒴", "Z": "𝒵",
}

_GREEK_SYMBOLS: dict[str, str] = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ϵ",
    "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ",
    "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν",
    "xi": "ξ", "pi": "π", "varpi": "ϖ", "rho": "ρ", "varrho": "ϱ",
    "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ", "phi": "ϕ",
    "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Alpha": "Α", "Beta": "Β", "Gamma": "Γ", "Delta": "Δ", "Epsilon": "Ε",
    "Zeta": "Ζ", "Eta": "Η", "Theta": "Θ", "Iota": "Ι", "Kappa": "Κ",
    "Lambda": "Λ", "Mu": "Μ", "Nu": "Ν", "Xi": "Ξ", "Pi": "Π",
    "Rho": "Ρ", "Sigma": "Σ", "Tau": "Τ", "Upsilon": "Υ", "Phi": "Φ",
    "Chi": "Χ", "Psi": "Ψ", "Omega": "Ω",
}

_REL_SYMBOLS: dict[str, str] = {
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠",
    "approx": "≈", "equiv": "≡", "sim": "∼", "simeq": "≃", "cong": "≅",
    "propto": "∝", "ll": "≪", "gg": "≫", "in": "∈", "notin": "∉", "ni": "∋",
    "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "supseteq": "⊇",
    "to": "→", "rightarrow": "→", "leftarrow": "←", "gets": "←",
    "leftrightarrow": "↔", "Rightarrow": "⇒", "implies": "⇒",
    "Leftarrow": "⇐", "Leftrightarrow": "⇔", "iff": "⇔",
    "mapsto": "↦", "longrightarrow": "⟶", "longleftarrow": "⟵",
    "Longrightarrow": "⟹", "uparrow": "↑", "downarrow": "↓",
    "perp": "⊥", "parallel": "∥", "mid": "∣", "models": "⊨", "vdash": "⊢",
}

_BINOP_SYMBOLS: dict[str, str] = {
    "times": "×", "cdot": "·", "pm": "±", "mp": "∓", "div": "÷",
    "ast": "∗", "star": "⋆", "circ": "∘", "bullet": "•",
    "oplus": "⊕", "ominus": "⊖", "otimes": "⊗", "odot": "⊙",
    "cup": "∪", "cap": "∩", "setminus": "∖",
    "land": "∧", "wedge": "∧", "lor": "∨", "vee": "∨",
}

_BIG_OPS: dict[str, str] = {
    "sum": "∑", "prod": "∏", "coprod": "∐",
    "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮",
    "bigcup": "⋃", "bigcap": "⋂", "bigoplus": "⨁", "bigotimes": "⨂",
    "bigvee": "⋁", "bigwedge": "⋀",
}

_LIMIT_FUNCS: set[str] = {
    "lim", "limsup", "liminf", "sup", "inf", "max", "min", "argmax", "argmin",
}

_UPRIGHT_FUNCS: dict[str, str] = {
    "log": "log", "ln": "ln", "exp": "exp",
    "sin": "sin", "cos": "cos", "tan": "tan", "cot": "cot", "sec": "sec", "csc": "csc",
    "arcsin": "arcsin", "arccos": "arccos", "arctan": "arctan",
    "sinh": "sinh", "cosh": "cosh", "tanh": "tanh",
    "lim": "lim", "limsup": "lim sup", "liminf": "lim inf",
    "sup": "sup", "inf": "inf", "max": "max", "min": "min",
    "arg": "arg", "argmax": "arg max", "argmin": "arg min",
    "det": "det", "dim": "dim", "gcd": "gcd", "ker": "ker",
    "Pr": "Pr", "deg": "deg", "mod": "mod", "bmod": "mod",
}

_MISC_SYMBOLS: dict[str, str] = {
    "cdots": "⋯", "ldots": "…", "dots": "…", "vdots": "⋮", "ddots": "⋱",
    "emptyset": "∅", "varnothing": "∅", "forall": "∀", "exists": "∃", "nexists": "∄",
    "neg": "¬", "lnot": "¬", "partial": "∂", "nabla": "∇", "infty": "∞",
    "hbar": "ℏ", "ell": "ℓ", "angle": "∠", "degree": "°", "prime": "′",
    "top": "⊤", "bot": "⊥", "aleph": "ℵ", "Re": "ℜ", "Im": "ℑ",
    "wp": "℘", "checkmark": "✓", "triangle": "△",
}

_LEFT_DELIMS: dict[str, str] = {
    "langle": "⟨", "lfloor": "⌊", "lceil": "⌈", "lbrace": "{", "{": "{",
}
_RIGHT_DELIMS: dict[str, str] = {
    "rangle": "⟩", "rfloor": "⌋", "rceil": "⌉", "rbrace": "}", "}": "}",
}
_NEUTRAL_DELIMS: dict[str, str] = {
    "vert": "|", "Vert": "‖", "|": "‖",
}

_SPACE_COMMANDS: dict[str, str] = {
    ",": "\u2009", ";": "\u2004", ":": "\u2005", "!": "", " ": "\u00a0",
    "quad": "\u2003", "qquad": "\u2003\u2003", "enspace": "\u2002", "thinspace": "\u2009",
}

_SIZE_COMMANDS: set[str] = {
    "big", "Big", "bigg", "Bigg",
    "bigl", "Bigl", "biggl", "Biggl",
    "bigr", "Bigr", "biggr", "Biggr",
    "bigm", "Bigm", "biggm", "Biggm",
}

_NOOP_COMMANDS: set[str] = {
    "displaystyle", "textstyle", "scriptstyle", "scriptscriptstyle",
    "limits", "nolimits", "nonumber", "notag", "allowbreak",
}

_NOOP_WITH_ARG: set[str] = {"label", "tag", "hspace", "vspace", "phantom", "hphantom"}

_TEXT_COMMANDS: dict[str, str] = {
    "text": "text", "textrm": "rm", "mathrm": "rm",
    "mathbf": "bf", "textbf": "bf", "boldsymbol": "bf", "bm": "bf",
    "mathit": "it", "textit": "it", "mathsf": "sf", "mathtt": "tt",
}

_ACCENT_COMMANDS: dict[str, str] = {
    "hat": "hat", "widehat": "hat",
    "bar": "bar", "overline": "bar",
    "tilde": "tilde", "widetilde": "tilde",
    "vec": "vec", "dot": "dot", "ddot": "ddot",
    "underline": "underline",
}

_ENV_BRACKETS: dict[str, tuple[str, str]] = {
    "pmatrix": ("(", ")"),
    "bmatrix": ("[", "]"),
    "Bmatrix": ("{", "}"),
    "vmatrix": ("|", "|"),
    "Vmatrix": ("‖", "‖"),
    "matrix": ("", ""),
    "smallmatrix": ("(", ")"),
    "array": ("", ""),
}

_ALIGNED_ENVS: set[str] = {
    "aligned", "align", "align*", "equation", "equation*", "gather", "gather*",
    "split", "multline", "multline*",
}


@dataclass(frozen=True)
class MathPlaceholder:
    """Extracted math region awaiting HTML reinjection."""

    token: str
    tex: str
    display: bool


def _is_line_start(text: str, idx: int) -> bool:
    if idx == 0:
        return True
    return text[idx - 1] == "\n"


def _line_prefix(text: str, idx: int) -> str:
    line_start = text.rfind("\n", 0, idx) + 1
    return text[line_start:idx]


def _in_blockquote_line(text: str, idx: int) -> bool:
    return _line_prefix(text, idx).lstrip(" \t").startswith(">")


def _needs_block_pad_before(out_parts: list[str], text: str, start: int) -> bool:
    if _in_blockquote_line(text, start):
        return False
    prev_tail = "".join(out_parts[-2:]) if out_parts else ""
    if not prev_tail:
        return False
    return not prev_tail.endswith("\n\n")


def _needs_block_pad_after(text: str, end: int) -> bool:
    if _in_blockquote_line(text, end):
        return False
    rest = text[end:]
    if not rest:
        return False
    return not rest.startswith("\n\n")


def _find_unescaped_closing(text: str, start: int, closing: str, *, same_line: bool) -> int:
    """Find the closing delimiter index or -1 if none qualifies."""
    n = len(text)
    i = start
    while i < n:
        ch = text[i]
        if same_line and ch == "\n":
            return -1
        if text.startswith(closing, i):
            return i
        if ch == "\\":
            i += 2
            continue
        i += 1
    return -1


def _find_inline_dollar_close(text: str, start: int) -> int:
    """Find a closing single `$` on the same line that is not currency or escaped."""
    n = len(text)
    i = start
    while i < n:
        ch = text[i]
        if ch == "\n":
            return -1
        if ch == "\\":
            i += 2
            continue
        if ch == "$":
            prev_ch = text[i - 1]
            next_ch = text[i + 1] if i + 1 < n else ""
            if next_ch == "$":
                # Skip `$$` inside single-line scan.
                i += 2
                continue
            if prev_ch not in (" ", "\t", "\r", "\n") and not next_ch.isdigit():
                return i
        i += 1
    return -1


def extract_math_placeholders(md_text: str) -> tuple[str, list[MathPlaceholder]]:
    """Replace LaTeX math segments outside code/escapes with safe placeholders."""
    text = md_text or ""
    if "$" not in text and "\\(" not in text and "\\[" not in text:
        return text, []

    out: list[str] = []
    placeholders: list[MathPlaceholder] = []
    n = len(text)
    i = 0

    while i < n:
        # 1. Fenced code block: ``` or ~~~ at line start (up to 3 leading spaces)
        if _is_line_start(text, i):
            j = i
            while j < n and j - i < 3 and text[j] == " ":
                j += 1
            if j < n and text[j] in ("`", "~"):
                fence_char = text[j]
                k = j
                while k < n and text[k] == fence_char:
                    k += 1
                fence_len = k - j
                if fence_len >= 3:
                    line_end = text.find("\n", k)
                    if line_end < 0:
                        out.append(text[i:])
                        break
                    pos = line_end + 1
                    close_pos = -1
                    while pos < n:
                        next_nl = text.find("\n", pos)
                        end_line = n if next_nl < 0 else next_nl
                        stripped = text[pos:end_line].strip()
                        if (
                            len(stripped) >= fence_len
                            and set(stripped) == {fence_char}
                        ):
                            close_pos = end_line if next_nl < 0 else next_nl + 1
                            break
                        if next_nl < 0:
                            break
                        pos = next_nl + 1
                    if close_pos < 0:
                        out.append(text[i:])
                        break
                    out.append(text[i:close_pos])
                    i = close_pos
                    continue

        ch = text[i]

        # 2. Inline code span (`...` with matching backtick run)
        if ch == "`":
            tick_end = i
            while tick_end < n and text[tick_end] == "`":
                tick_end += 1
            ticks = text[i:tick_end]
            close_idx = text.find(ticks, tick_end)
            if close_idx >= 0:
                end_span = close_idx + len(ticks)
                out.append(text[i:end_span])
                i = end_span
                continue
            out.append(ticks)
            i = tick_end
            continue

        # 3. Backslash escapes & \[...\] / \(...\)
        if ch == "\\":
            if i + 1 < n:
                nxt = text[i + 1]
                if nxt == "[":
                    close_idx = _find_unescaped_closing(text, i + 2, "\\]", same_line=False)
                    if close_idx >= 0:
                        tex = text[i + 2 : close_idx].strip()
                        if tex:
                            token = f"{_BLOCK_PREFIX}{len(placeholders)}{_TOKEN_SUFFIX}"
                            placeholders.append(MathPlaceholder(token=token, tex=tex, display=True))
                            if _needs_block_pad_before(out, text, i):
                                out.append("\n\n")
                            out.append(token)
                            i = close_idx + 2
                            if _needs_block_pad_after(text, i):
                                out.append("\n\n")
                            continue
                elif nxt == "(":
                    close_idx = _find_unescaped_closing(text, i + 2, "\\)", same_line=False)
                    if close_idx >= 0:
                        tex = text[i + 2 : close_idx]
                        if tex.strip() and "\n\n" not in tex:
                            token = f"{_INLINE_PREFIX}{len(placeholders)}{_TOKEN_SUFFIX}"
                            placeholders.append(MathPlaceholder(token=token, tex=tex.strip(), display=False))
                            out.append(token)
                            i = close_idx + 2
                            continue
                elif nxt == "$":
                    out.append("\\$")
                    i += 2
                    continue
            out.append(ch)
            i += 1
            continue

        # 4. Display math $$...$$
        if ch == "$" and i + 1 < n and text[i + 1] == "$":
            close_idx = _find_unescaped_closing(text, i + 2, "$$", same_line=False)
            if close_idx >= 0:
                tex = text[i + 2 : close_idx].strip()
                if tex:
                    token = f"{_BLOCK_PREFIX}{len(placeholders)}{_TOKEN_SUFFIX}"
                    placeholders.append(MathPlaceholder(token=token, tex=tex, display=True))
                    if _needs_block_pad_before(out, text, i):
                        out.append("\n\n")
                    out.append(token)
                    i = close_idx + 2
                    if _needs_block_pad_after(text, i):
                        out.append("\n\n")
                    continue

        # 5. Inline math $...$ (guard against $100 / 5$ / empty)
        if ch == "$":
            prev_ch = text[i - 1] if i > 0 else ""
            next_ch = text[i + 1] if i + 1 < n else ""
            if (
                prev_ch != "\\"
                and prev_ch != "$"
                and not prev_ch.isdigit()
                and next_ch not in ("", " ", "\t", "\r", "\n", "$")
            ):
                close_idx = _find_inline_dollar_close(text, i + 1)
                if close_idx > i + 1:
                    tex = text[i + 1 : close_idx].strip()
                    if tex:
                        token = f"{_INLINE_PREFIX}{len(placeholders)}{_TOKEN_SUFFIX}"
                        placeholders.append(MathPlaceholder(token=token, tex=tex, display=False))
                        out.append(token)
                        i = close_idx + 1
                        continue

        out.append(ch)
        i += 1

    return "".join(out), placeholders


# ---------------------------------------------------------------------------
# AST & recursive-descent LaTeX parser
# ---------------------------------------------------------------------------


class MathNode:
    """Base class for parsed math AST nodes."""


@dataclass(frozen=True)
class SeqNode(MathNode):
    items: tuple[MathNode, ...]


@dataclass(frozen=True)
class IdentNode(MathNode):
    text: str


@dataclass(frozen=True)
class LiteralNode(MathNode):
    text: str
    kind: str = "normal"  # num, func, text, op, rel, punct, open, close, bigop, space, raw


@dataclass(frozen=True)
class StyledNode(MathNode):
    node: MathNode
    style: str  # rm, bf, it, sf, tt, text


@dataclass(frozen=True)
class ScriptsNode(MathNode):
    base: MathNode
    sub: MathNode | None = None
    sup: MathNode | None = None
    primes: str = ""


@dataclass(frozen=True)
class FracNode(MathNode):
    num: MathNode
    den: MathNode


@dataclass(frozen=True)
class BinomNode(MathNode):
    top: MathNode
    bottom: MathNode


@dataclass(frozen=True)
class SqrtNode(MathNode):
    radicand: MathNode
    index: MathNode | None = None


@dataclass(frozen=True)
class AccentNode(MathNode):
    kind: str
    base: MathNode


@dataclass(frozen=True)
class DelimitedNode(MathNode):
    left: str
    right: str
    body: MathNode


@dataclass(frozen=True)
class EnvNode(MathNode):
    name: str
    rows: tuple[tuple[MathNode, ...], ...]


def _as_seq(nodes: list[MathNode]) -> MathNode:
    if len(nodes) == 1:
        return nodes[0]
    return SeqNode(tuple(nodes))


class _LatexParser:
    def __init__(self, tex: str) -> None:
        self._s = tex
        self._n = len(tex)
        self._i = 0

    def parse(self) -> MathNode:
        return self._parse_seq()

    def _skip_ws(self) -> None:
        while self._i < self._n and self._s[self._i].isspace():
            self._i += 1

    def _peek(self) -> str:
        if self._i < self._n:
            return self._s[self._i]
        return ""

    def _read_cmd_name(self) -> str:
        """Read command name right after backslash."""
        if self._i >= self._n:
            return ""
        ch = self._s[self._i]
        if ch.isalpha():
            start = self._i
            while self._i < self._n and (self._s[self._i].isalpha() or self._s[self._i] == "*"):
                self._i += 1
                if self._s[self._i - 1] == "*":
                    break
            return self._s[start : self._i]
        self._i += 1
        return ch

    def _read_raw_group(self) -> str:
        self._skip_ws()
        if self._i < self._n and self._s[self._i] == "{":
            self._i += 1
            depth = 1
            start = self._i
            while self._i < self._n and depth > 0:
                c = self._s[self._i]
                if c == "\\" and self._i + 1 < self._n:
                    self._i += 2
                    continue
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        val = self._s[start:self._i]
                        self._i += 1
                        return val
                self._i += 1
            return self._s[start:self._i]
        if self._i < self._n:
            c = self._s[self._i]
            self._i += 1
            return c
        return ""

    def _read_bracket_arg(self) -> MathNode | None:
        self._skip_ws()
        if self._i < self._n and self._s[self._i] == "[":
            self._i += 1
            node = self._parse_seq(stop_chars={"]"})
            if self._i < self._n and self._s[self._i] == "]":
                self._i += 1
            return node
        return None

    def _parse_arg(self) -> MathNode:
        self._skip_ws()
        if self._i >= self._n:
            return SeqNode(())
        if self._s[self._i] == "{":
            self._i += 1
            inner = self._parse_seq(stop_chars={"}"})
            if self._i < self._n and self._s[self._i] == "}":
                self._i += 1
            return inner
        return self._parse_atom()

    def _parse_seq(
        self,
        *,
        stop_chars: set[str] | None = None,
        stop_on_right: bool = False,
        stop_env: str | None = None,
    ) -> MathNode:
        items: list[MathNode] = []
        while self._i < self._n:
            ch = self._s[self._i]
            if ch.isspace():
                self._i += 1
                continue
            if stop_chars and ch in stop_chars:
                break
            if ch == "}" and (not stop_chars or "}" not in stop_chars):
                # Stray closing brace: consume safely instead of looping.
                self._i += 1
                continue
            if ch == "\\":
                save_i = self._i
                self._i += 1
                cmd = self._read_cmd_name()
                if stop_on_right and cmd == "right":
                    self._i = save_i
                    break
                if stop_env is not None and cmd == "end":
                    end_name = self._read_raw_group().strip()
                    if end_name == stop_env:
                        self._i = save_i
                        break
                    # Mismatched \end{...}; rewind and let normal handling proceed.
                if stop_env is not None and cmd == "\\":
                    self._i = save_i
                    break
                self._i = save_i
            node = self._parse_scripted_atom()
            if node is not None:
                items.append(node)
        return _as_seq(items)

    def _parse_scripted_atom(self) -> MathNode | None:
        base = self._parse_atom()
        if base is None:
            return None

        sub: MathNode | None = None
        sup: MathNode | None = None
        primes: list[str] = []

        while True:
            self._skip_ws()
            if self._i >= self._n:
                break
            ch = self._s[self._i]
            if ch == "'":
                self._i += 1
                primes.append("′")
            elif ch == "_":
                self._i += 1
                parsed = self._parse_arg()
                sub = parsed if sub is None else SeqNode((sub, parsed))
            elif ch == "^":
                self._i += 1
                parsed = self._parse_arg()
                sup = parsed if sup is None else SeqNode((sup, parsed))
            else:
                break

        if sub is not None or sup is not None or primes:
            return ScriptsNode(base=base, sub=sub, sup=sup, primes="".join(primes))
        return base

    def _parse_delim_token(self) -> str:
        self._skip_ws()
        if self._i >= self._n:
            return ""
        ch = self._s[self._i]
        if ch == "\\":
            self._i += 1
            cmd = self._read_cmd_name()
            if cmd in _LEFT_DELIMS:
                return _LEFT_DELIMS[cmd]
            if cmd in _RIGHT_DELIMS:
                return _RIGHT_DELIMS[cmd]
            if cmd in _NEUTRAL_DELIMS:
                return _NEUTRAL_DELIMS[cmd]
            return cmd
        self._i += 1
        return "" if ch == "." else ch

    def _parse_atom(self) -> MathNode | None:
        self._skip_ws()
        if self._i >= self._n:
            return None
        ch = self._s[self._i]

        if ch == "{":
            self._i += 1
            inner = self._parse_seq(stop_chars={"}"})
            if self._i < self._n and self._s[self._i] == "}":
                self._i += 1
            return inner

        if ch == "\\":
            self._i += 1
            cmd = self._read_cmd_name()
            return self._parse_command(cmd)

        if ch.isdigit():
            start = self._i
            while self._i < self._n and (
                self._s[self._i].isdigit()
                or (
                    self._s[self._i] == "."
                    and self._i + 1 < self._n
                    and self._s[self._i + 1].isdigit()
                )
            ):
                self._i += 1
            return LiteralNode(self._s[start : self._i], kind="num")

        if ch.isalpha():
            self._i += 1
            return IdentNode(ch)

        self._i += 1
        if ch in ("+", "-", "*", "/"):
            return LiteralNode("−" if ch == "-" else ch, kind="op")
        if ch in ("=", "<", ">"):
            return LiteralNode(ch, kind="rel")
        if ch in (",", ";", ":", "."):
            return LiteralNode(ch, kind="punct")
        if ch in ("(", "["):
            return LiteralNode(ch, kind="open")
        if ch in (")", "]"):
            return LiteralNode(ch, kind="close")
        if ch == "|":
            return LiteralNode("|", kind="raw")
        return LiteralNode(ch, kind="raw")

    def _parse_command(self, cmd: str) -> MathNode | None:
        if not cmd:
            return None
        if cmd in _NOOP_COMMANDS or cmd in _SIZE_COMMANDS:
            return None
        if cmd in _NOOP_WITH_ARG:
            self._read_raw_group()
            return None
        if cmd in _SPACE_COMMANDS:
            return LiteralNode(_SPACE_COMMANDS[cmd], kind="space")
        if cmd in _GREEK_SYMBOLS:
            return LiteralNode(_GREEK_SYMBOLS[cmd], kind="ident_greek")
        if cmd in _REL_SYMBOLS:
            return LiteralNode(_REL_SYMBOLS[cmd], kind="rel")
        if cmd in _BINOP_SYMBOLS:
            return LiteralNode(_BINOP_SYMBOLS[cmd], kind="op")
        if cmd in _BIG_OPS:
            return LiteralNode(_BIG_OPS[cmd], kind="bigop")
        if cmd in _UPRIGHT_FUNCS:
            kind = "bigop_text" if cmd in _LIMIT_FUNCS else "func"
            return LiteralNode(_UPRIGHT_FUNCS[cmd], kind=kind)
        if cmd in _MISC_SYMBOLS:
            return LiteralNode(_MISC_SYMBOLS[cmd], kind="raw")
        if cmd in _LEFT_DELIMS:
            return LiteralNode(_LEFT_DELIMS[cmd], kind="open")
        if cmd in _RIGHT_DELIMS:
            return LiteralNode(_RIGHT_DELIMS[cmd], kind="close")
        if cmd in _NEUTRAL_DELIMS:
            return LiteralNode(_NEUTRAL_DELIMS[cmd], kind="raw")

        if cmd in ("%", "_", "$", "&", "#"):
            return LiteralNode(cmd, kind="raw")

        if cmd in ("frac", "dfrac", "tfrac", "cfrac"):
            num = self._parse_arg()
            den = self._parse_arg()
            return FracNode(num=num, den=den)

        if cmd in ("binom", "dbinom", "tbinom"):
            top = self._parse_arg()
            bottom = self._parse_arg()
            return BinomNode(top=top, bottom=bottom)

        if cmd == "sqrt":
            idx = self._read_bracket_arg()
            radicand = self._parse_arg()
            return SqrtNode(radicand=radicand, index=idx)

        if cmd in _ACCENT_COMMANDS:
            base = self._parse_arg()
            return AccentNode(kind=_ACCENT_COMMANDS[cmd], base=base)

        if cmd in _TEXT_COMMANDS:
            style = _TEXT_COMMANDS[cmd]
            if cmd in ("text", "textrm", "textbf", "textit"):
                raw_text = self._read_raw_group()
                return StyledNode(LiteralNode(raw_text, kind="text"), style=style)
            return StyledNode(self._parse_arg(), style=style)

        if cmd == "operatorname":
            raw_name = self._read_raw_group().strip()
            kind = "bigop_text" if raw_name in _LIMIT_FUNCS else "func"
            return LiteralNode(raw_name, kind=kind)

        if cmd == "mathbb":
            inner = self._read_raw_group()
            mapped = "".join(_BLACKBOARD_MAP.get(c, c) for c in inner)
            return LiteralNode(mapped, kind="raw")

        if cmd == "mathcal":
            inner = self._read_raw_group()
            mapped = "".join(_CAL_MAP.get(c, c) for c in inner)
            return LiteralNode(mapped, kind="raw")

        if cmd == "left":
            left_delim = self._parse_delim_token()
            body = self._parse_seq(stop_on_right=True)
            right_delim = ""
            self._skip_ws()
            if self._s.startswith("\\right", self._i):
                self._i += len("\\right")
                right_delim = self._parse_delim_token()
            return DelimitedNode(left=left_delim, right=right_delim, body=body)

        if cmd == "right":
            # Unmatched \right: read delimiter safely.
            delim = self._parse_delim_token()
            return LiteralNode(delim, kind="close") if delim else None

        if cmd == "begin":
            env_name = self._read_raw_group().strip()
            return self._parse_env(env_name)

        if cmd == "end":
            self._read_raw_group()
            return None

        if cmd == "\\":
            return LiteralNode(" ", kind="space")

        # Unknown command: render cleanly as upright identifier text without raw slash crash.
        return LiteralNode(cmd, kind="raw")

    def _parse_env(self, env_name: str) -> EnvNode:
        if env_name == "array":
            # Consume column specification argument like {cc|c}.
            self._read_raw_group()

        rows: list[tuple[MathNode, ...]] = []
        current_row: list[MathNode] = []

        while self._i < self._n:
            cell = self._parse_seq(stop_chars={"&"}, stop_env=env_name)
            current_row.append(cell)

            self._skip_ws()
            if self._i < self._n and self._s[self._i] == "&":
                self._i += 1
                continue

            if self._s.startswith("\\\\", self._i):
                self._i += 2
                # Optional spacing argument like \\[4pt]
                if self._i < self._n and self._s[self._i] == "[":
                    end_opt = self._s.find("]", self._i)
                    if end_opt >= 0:
                        self._i = end_opt + 1
                rows.append(tuple(current_row))
                current_row = []
                continue

            if self._s.startswith("\\end", self._i):
                self._i += len("\\end")
                self._read_raw_group()
                break

            break

        if current_row and not (
            len(current_row) == 1
            and isinstance(current_row[0], SeqNode)
            and not current_row[0].items
        ):
            rows.append(tuple(current_row))

        return EnvNode(name=env_name, rows=tuple(rows))


# ---------------------------------------------------------------------------
# Qt QTextDocument-compatible HTML renderer
# ---------------------------------------------------------------------------


def _has_stacked_layout(node: MathNode) -> bool:
    """Return True when display math benefits from vertical table alignment."""
    if isinstance(node, (FracNode, BinomNode, EnvNode)):
        return True
    if isinstance(node, SeqNode):
        return any(_has_stacked_layout(child) for child in node.items)
    if isinstance(node, DelimitedNode):
        return _has_stacked_layout(node.body)
    if isinstance(node, StyledNode):
        return _has_stacked_layout(node.node)
    if isinstance(node, AccentNode):
        return _has_stacked_layout(node.base)
    if isinstance(node, SqrtNode):
        return _has_stacked_layout(node.radicand)
    if isinstance(node, ScriptsNode):
        if _is_stacked_bigop(node.base) and (node.sub is not None or node.sup is not None):
            return True
        return _has_stacked_layout(node.base)
    return False


def _is_stacked_bigop(node: MathNode) -> bool:
    return isinstance(node, LiteralNode) and node.kind in ("bigop", "bigop_text")


def _is_compound_for_inline_frac(node: MathNode) -> bool:
    """Return True if inline a/b needs parentheses around numerator or denominator."""
    if isinstance(node, SeqNode):
        return len(node.items) > 1
    if isinstance(node, (FracNode, BinomNode)):
        return True
    return False


def _plain_chars(node: MathNode) -> str | None:
    if isinstance(node, IdentNode):
        return node.text
    if isinstance(node, LiteralNode) and node.kind in ("ident_greek", "num", "raw", "text"):
        return node.text
    if isinstance(node, SeqNode) and len(node.items) == 1:
        return _plain_chars(node.items[0])
    return None


def _can_be_unary_prev(prev: MathNode | None) -> bool:
    if prev is None:
        return True
    if isinstance(prev, LiteralNode):
        return prev.kind in ("op", "rel", "open", "punct", "bigop")
    return False


class _QtMathRenderer:
    def __init__(self, *, display: bool, is_dark: bool) -> None:
        self.display = display
        self.is_dark = is_dark
        self.text_color = "#E6EDF3" if is_dark else "#1F2328"
        self.box_bg = "#1C2128" if is_dark else "#F6F8FA"
        self.border_color = "#30363D" if is_dark else "#D8DEE4"
        self.font_size = "15px" if display else "14.5px"

    def render(self, root: MathNode) -> str:
        if not self.display:
            body = self._render_inline(root)
            return f'<span class="math-inline">{body}</span>'

        if _has_stacked_layout(root):
            inner_html = self._render_block_aligned(root)
        else:
            inner_html = self._render_inline(root, in_display=True)

        td_style = (
            f"border: none; padding: 10px 14px; "
            f"font-family: {_MATH_FONT_FAMILY}; font-size: {self.font_size}; "
            f"color: {self.text_color};"
        )
        return (
            f'<table width="100%" cellspacing="0" cellpadding="0" '
            f'style="background-color: {self.box_bg}; border: 1px solid {self.border_color}; '
            f'margin: 8px 0;">'
            f'<tr><td align="center" style="{td_style}">{inner_html}</td></tr>'
            f"</table>"
        )

    def _cell_style(self, extra: str = "") -> str:
        base = (
            f"border: none; margin: 0; vertical-align: middle; "
            f"font-family: {_MATH_FONT_FAMILY}; font-size: {self.font_size}; "
            f"color: {self.text_color};"
        )
        return f"{base} {extra}".strip()

    def _render_block_aligned(self, node: MathNode) -> str:
        """Render an expression containing stacked structures inside a borderless row table."""
        if isinstance(node, EnvNode):
            return self._render_env(node)

        items = list(node.items) if isinstance(node, SeqNode) else [node]
        cells: list[str] = []
        run: list[MathNode] = []
        prev_significant: MathNode | None = None

        def flush_run() -> None:
            if not run:
                return
            html_part = self._render_seq_items(
                run, prev_outside=prev_before_run, in_display=True, in_script=False
            )
            if html_part:
                cells.append(
                    f'<td style="{self._cell_style("padding: 0 1px;")}">{html_part}</td>'
                )
            run.clear()

        prev_before_run: MathNode | None = None
        for item in items:
            if _has_stacked_layout(item):
                flush_run()
                if isinstance(item, FracNode):
                    cells.append(f'<td style="{self._cell_style("padding: 0 3px;")}">{self._render_stacked_frac(item)}</td>')
                elif isinstance(item, BinomNode):
                    cells.append(f'<td style="{self._cell_style("padding: 0 3px;")}">{self._render_stacked_binom(item)}</td>')
                elif isinstance(item, ScriptsNode) and _is_stacked_bigop(item.base):
                    cells.append(f'<td style="{self._cell_style("padding: 0 3px;")}">{self._render_stacked_bigop(item)}</td>')
                elif isinstance(item, EnvNode):
                    cells.append(f'<td style="{self._cell_style("padding: 0 2px;")}">{self._render_env(item)}</td>')
                elif isinstance(item, DelimitedNode):
                    inner = self._render_block_aligned(item.body)
                    left_html = (
                        f'<td style="{self._cell_style("padding: 0 2px; font-size: 20px;")}">{html.escape(item.left)}</td>'
                        if item.left
                        else ""
                    )
                    right_html = (
                        f'<td style="{self._cell_style("padding: 0 2px; font-size: 20px;")}">{html.escape(item.right)}</td>'
                        if item.right
                        else ""
                    )
                    cells.append(
                        f'<td style="{self._cell_style("padding: 0;")}">'
                        f'<table cellspacing="0" cellpadding="0" style="border: none; margin: 0; width: auto;">'
                        f"<tr>{left_html}<td style=\"{self._cell_style('padding: 0;')}\">{inner}</td>{right_html}</tr>"
                        f"</table></td>"
                    )
                elif isinstance(item, SqrtNode):
                    cells.append(f'<td style="{self._cell_style("padding: 0 2px;")}">{self._render_sqrt(item, in_display=True, in_script=False)}</td>')
                else:
                    cells.append(
                        f'<td style="{self._cell_style("padding: 0 1px;")}">{self._render_inline(item, in_display=True)}</td>'
                    )
                prev_significant = item
                prev_before_run = item
            else:
                if not run:
                    prev_before_run = prev_significant
                run.append(item)
                prev_significant = item

        flush_run()
        if not cells:
            return ""
        return (
            '<table align="center" cellspacing="0" cellpadding="0" '
            'style="border: none; margin: 0; width: auto;">'
            f"<tr>{''.join(cells)}</tr>"
            "</table>"
        )

    def _render_stacked_frac(self, node: FracNode) -> str:
        num_html = self._render_inline(node.num, in_display=True)
        den_html = self._render_inline(node.den, in_display=True)
        top_td = (
            f"border: none; border-bottom: 1px solid {self.text_color}; "
            f"padding: 0 5px 2px 5px; text-align: center; "
            f"font-family: {_MATH_FONT_FAMILY}; font-size: 14px; color: {self.text_color};"
        )
        bot_td = (
            f"border: none; padding: 2px 5px 0 5px; text-align: center; "
            f"font-family: {_MATH_FONT_FAMILY}; font-size: 14px; color: {self.text_color};"
        )
        return (
            '<table cellspacing="0" cellpadding="0" '
            'style="border: none; margin: 0; width: auto;">'
            f'<tr><td align="center" style="{top_td}">{num_html}</td></tr>'
            f'<tr><td align="center" style="{bot_td}">{den_html}</td></tr>'
            "</table>"
        )

    def _render_stacked_binom(self, node: BinomNode) -> str:
        top_html = self._render_inline(node.top, in_display=True)
        bot_html = self._render_inline(node.bottom, in_display=True)
        inner_td = (
            f"border: none; padding: 1px 3px; text-align: center; "
            f"font-family: {_MATH_FONT_FAMILY}; font-size: 13.5px; color: {self.text_color};"
        )
        paren_td = self._cell_style("padding: 0 1px; font-size: 26px;")
        stack = (
            '<table cellspacing="0" cellpadding="0" style="border: none; margin: 0; width: auto;">'
            f'<tr><td align="center" style="{inner_td}">{top_html}</td></tr>'
            f'<tr><td align="center" style="{inner_td}">{bot_html}</td></tr>'
            "</table>"
        )
        return (
            '<table cellspacing="0" cellpadding="0" style="border: none; margin: 0; width: auto;">'
            f'<tr><td style="{paren_td}">(</td><td style="{self._cell_style("padding: 0;")}">{stack}</td>'
            f'<td style="{paren_td}">)</td></tr></table>'
        )

    def _render_stacked_bigop(self, node: ScriptsNode) -> str:
        op_html = self._render_inline(node.base, in_display=True)
        is_integral = isinstance(node.base, LiteralNode) and node.base.text in ("∫", "∬", "∭", "∮")
        if is_integral:
            sup_html = f"<sup>{self._render_inline(node.sup, in_script=True)}</sup>" if node.sup else ""
            sub_html = f"<sub>{self._render_inline(node.sub, in_script=True)}</sub>" if node.sub else ""
            return f'<span style="font-size: 19px;">{op_html}</span>{sub_html}{sup_html}'

        rows: list[str] = []
        small_style = (
            f"border: none; padding: 0 2px; text-align: center; "
            f"font-family: {_MATH_FONT_FAMILY}; font-size: 11px; color: {self.text_color};"
        )
        op_style = (
            f"border: none; padding: 0 2px; text-align: center; "
            f"font-family: {_MATH_FONT_FAMILY}; font-size: 18px; color: {self.text_color};"
        )
        if node.sup is not None:
            rows.append(
                f'<tr><td align="center" style="{small_style}">'
                f"{self._render_inline(node.sup, in_script=True)}</td></tr>"
            )
        rows.append(f'<tr><td align="center" style="{op_style}">{op_html}</td></tr>')
        if node.sub is not None:
            rows.append(
                f'<tr><td align="center" style="{small_style}">'
                f"{self._render_inline(node.sub, in_script=True)}</td></tr>"
            )
        return (
            '<table cellspacing="0" cellpadding="0" style="border: none; margin: 0; width: auto;">'
            f"{''.join(rows)}</table>"
        )

    def _render_env(self, node: EnvNode) -> str:
        if not node.rows:
            return ""

        if node.name == "cases":
            row_trs: list[str] = []
            for row in node.rows:
                cell_tds = []
                for idx, cell in enumerate(row):
                    pad = "padding: 3px 10px 3px 0;" if idx == 0 else "padding: 3px 4px;"
                    cell_html = self._render_inline(cell, in_display=True)
                    cell_tds.append(f'<td align="left" style="{self._cell_style(pad)}">{cell_html}</td>')
                row_trs.append(f"<tr>{''.join(cell_tds)}</tr>")
            brace_font = max(24, min(48, 16 * len(node.rows)))
            inner_tbl = (
                '<table cellspacing="0" cellpadding="0" style="border: none; margin: 0; width: auto;">'
                f"{''.join(row_trs)}</table>"
            )
            return (
                '<table align="center" cellspacing="0" cellpadding="0" '
                'style="border: none; margin: 0; width: auto;"><tr>'
                f'<td style="{self._cell_style(f"padding: 0 4px 0 0; font-size: {brace_font}px;")}">{{</td>'
                f'<td style="{self._cell_style("padding: 0;")}">{inner_tbl}</td>'
                "</tr></table>"
            )

        if node.name in _ENV_BRACKETS:
            left_b, right_b = _ENV_BRACKETS[node.name]
            row_trs = []
            for row in node.rows:
                tds = [
                    f'<td align="center" style="{self._cell_style("padding: 3px 7px;")}">'
                    f"{self._render_inline(c, in_display=True)}</td>"
                    for c in row
                ]
                row_trs.append(f"<tr>{''.join(tds)}</tr>")
            inner_tbl = (
                '<table cellspacing="0" cellpadding="0" style="border: none; margin: 0; width: auto;">'
                f"{''.join(row_trs)}</table>"
            )
            if not left_b and not right_b:
                return inner_tbl
            delim_size = max(22, min(46, 16 * len(node.rows)))
            l_td = (
                f'<td style="{self._cell_style(f"padding: 0 3px 0 0; font-size: {delim_size}px;")}">{html.escape(left_b)}</td>'
                if left_b
                else ""
            )
            r_td = (
                f'<td style="{self._cell_style(f"padding: 0 0 0 3px; font-size: {delim_size}px;")}">{html.escape(right_b)}</td>'
                if right_b
                else ""
            )
            return (
                '<table align="center" cellspacing="0" cellpadding="0" '
                'style="border: none; margin: 0; width: auto;">'
                f'<tr>{l_td}<td style="{self._cell_style("padding: 0;")}">{inner_tbl}</td>{r_td}</tr>'
                "</table>"
            )

        # aligned / align / gather / equation
        row_trs = []
        is_aligned = node.name in ("aligned", "align", "align*", "split")
        for row in node.rows:
            if len(row) == 1:
                row_html = self._render_block_aligned(row[0]) if _has_stacked_layout(row[0]) else self._render_inline(row[0], in_display=True)
                row_trs.append(
                    f'<tr><td colspan="2" align="center" style="{self._cell_style("padding: 3px 4px;")}">'
                    f"{row_html}</td></tr>"
                )
            else:
                tds = []
                for idx, cell in enumerate(row):
                    align = "right" if (is_aligned and idx == 0) else "left"
                    c_html = self._render_block_aligned(cell) if _has_stacked_layout(cell) else self._render_inline(cell, in_display=True)
                    tds.append(
                        f'<td align="{align}" style="{self._cell_style("padding: 3px 4px;")}">{c_html}</td>'
                    )
                row_trs.append(f"<tr>{''.join(tds)}</tr>")
        return (
            '<table align="center" cellspacing="0" cellpadding="0" '
            'style="border: none; margin: 0; width: auto;">'
            f"{''.join(row_trs)}</table>"
        )

    def _render_inline(
        self,
        node: MathNode,
        *,
        in_display: bool = False,
        in_script: bool = False,
        prev: MathNode | None = None,
    ) -> str:
        if isinstance(node, SeqNode):
            return self._render_seq_items(
                list(node.items), prev_outside=prev, in_display=in_display, in_script=in_script
            )

        if isinstance(node, IdentNode):
            return f"<i>{html.escape(node.text)}</i>"

        if isinstance(node, LiteralNode):
            esc = html.escape(node.text)
            if node.kind == "ident_greek":
                return esc
            if node.kind == "num":
                return esc
            if node.kind in ("func", "bigop_text"):
                return f'<span style="font-style: normal;">{esc}</span>'
            if node.kind == "text":
                return f'<span style="font-family: \'Microsoft YaHei UI\', \'Segoe UI\', sans-serif; font-style: normal;">{esc}</span>'
            if node.kind == "op":
                if node.text in ("+", "−") and _can_be_unary_prev(prev):
                    return esc
                return esc if in_script else f" {esc} "
            if node.kind == "rel":
                return esc if in_script else f" {esc} "
            if node.kind == "punct":
                if node.text in (",", ";"):
                    return esc if in_script else f"{esc} "
                return esc
            return esc

        if isinstance(node, StyledNode):
            if isinstance(node.node, LiteralNode) and node.node.kind == "text":
                return self._render_inline(node.node, in_display=in_display, in_script=in_script)
            inner = self._render_upright_inner(node.node) if node.style in ("rm", "bf", "sf", "tt") else self._render_inline(node.node, in_display=in_display, in_script=in_script)
            if node.style == "bf":
                return f"<b>{inner}</b>"
            if node.style == "it":
                return f"<i>{inner}</i>"
            if node.style == "tt":
                return f'<span style="font-family: Consolas, monospace;">{inner}</span>'
            return f'<span style="font-style: normal;">{inner}</span>'

        if isinstance(node, ScriptsNode):
            base_html = self._render_inline(node.base, in_display=in_display, in_script=in_script, prev=prev)
            parts = [base_html]
            if node.primes:
                parts.append(html.escape(node.primes))
            if node.sub is not None:
                parts.append(f"<sub>{self._render_inline(node.sub, in_script=True)}</sub>")
            if node.sup is not None:
                parts.append(f"<sup>{self._render_inline(node.sup, in_script=True)}</sup>")
            if isinstance(node.base, LiteralNode) and node.base.kind in ("bigop", "bigop_text", "func"):
                parts.append(" ")
            return "".join(parts)

        if isinstance(node, FracNode):
            num_html = self._render_inline(node.num, in_script=in_script)
            den_html = self._render_inline(node.den, in_script=in_script)
            if _is_compound_for_inline_frac(node.num):
                num_html = f"({num_html})"
            if _is_compound_for_inline_frac(node.den):
                den_html = f"({den_html})"
            return f"{num_html}/{den_html}"

        if isinstance(node, BinomNode):
            top_html = self._render_inline(node.top, in_script=in_script)
            bot_html = self._render_inline(node.bottom, in_script=in_script)
            return f"C({top_html}, {bot_html})"

        if isinstance(node, SqrtNode):
            return self._render_sqrt(node, in_display=in_display, in_script=in_script)

        if isinstance(node, AccentNode):
            return self._render_accent(node, in_display=in_display, in_script=in_script)

        if isinstance(node, DelimitedNode):
            inner = self._render_inline(node.body, in_display=in_display, in_script=in_script)
            return f"{html.escape(node.left)}{inner}{html.escape(node.right)}"

        if isinstance(node, EnvNode):
            return self._render_env(node)

        return ""

    def _render_seq_items(
        self,
        items: list[MathNode],
        *,
        prev_outside: MathNode | None,
        in_display: bool,
        in_script: bool,
    ) -> str:
        parts: list[str] = []
        prev: MathNode | None = prev_outside
        for idx, item in enumerate(items):
            rendered = self._render_inline(
                item, in_display=in_display, in_script=in_script, prev=prev
            )
            # Add small breathing space after standalone upright function / bigop before argument.
            if (
                isinstance(item, LiteralNode)
                and item.kind in ("func", "bigop", "bigop_text")
                and idx + 1 < len(items)
                and not (
                    isinstance(items[idx + 1], LiteralNode)
                    and items[idx + 1].kind in ("open", "close", "punct")
                )
            ):
                rendered += " "
            parts.append(rendered)
            prev = item
        return "".join(parts)

    def _render_upright_inner(self, node: MathNode) -> str:
        if isinstance(node, IdentNode):
            return html.escape(node.text)
        if isinstance(node, SeqNode):
            return "".join(self._render_upright_inner(c) for c in node.items)
        return self._render_inline(node)

    def _render_sqrt(self, node: SqrtNode, *, in_display: bool, in_script: bool) -> str:
        inner = self._render_inline(node.radicand, in_display=in_display, in_script=in_script)
        prefix = f"<sup>{self._render_inline(node.index, in_script=True)}</sup>" if node.index else ""
        return f'{prefix}√<span style="text-decoration: overline;">{inner}</span>'

    def _render_accent(self, node: AccentNode, *, in_display: bool, in_script: bool) -> str:
        plain = _plain_chars(node.base)
        combining = {
            "hat": "\u0302",
            "tilde": "\u0303",
            "vec": "\u20d7",
            "dot": "\u0307",
            "ddot": "\u0308",
        }
        if node.kind == "bar":
            inner = self._render_inline(node.base, in_display=in_display, in_script=in_script)
            return f'<span style="text-decoration: overline;">{inner}</span>'
        if node.kind == "underline":
            inner = self._render_inline(node.base, in_display=in_display, in_script=in_script)
            return f'<span style="text-decoration: underline;">{inner}</span>'
        if plain and len(plain) == 1 and node.kind in combining:
            accented = html.escape(plain + combining[node.kind])
            if plain.isalpha() and plain.isascii():
                return f"<i>{accented}</i>"
            return accented
        inner = self._render_inline(node.base, in_display=in_display, in_script=in_script)
        if node.kind == "hat":
            return f'<span style="text-decoration: overline;">{inner}</span>'
        if node.kind == "vec":
            return f"{inner}\u20d7"
        return inner


def render_math_html(tex: str, *, display: bool = False, is_dark: bool = False) -> str:
    """Parse LaTeX math expression and render Qt-compatible HTML."""
    ast = _LatexParser(tex or "").parse()
    return _QtMathRenderer(display=display, is_dark=is_dark).render(ast)


def inject_math_html(
    html_body: str,
    placeholders: list[MathPlaceholder],
    *,
    is_dark: bool = False,
) -> str:
    """Replace math placeholder tokens in Markdown HTML output with rendered math HTML."""
    if not placeholders:
        return html_body

    result = html_body
    for item in placeholders:
        rendered = render_math_html(item.tex, display=item.display, is_dark=is_dark)
        if item.display:
            token_re = re.escape(item.token)
            # Cleanly unwrap `<p>TOKEN</p>` or `<p><br />\nTOKEN</p>` emitted by Markdown + nl2br.
            wrapped_pattern = rf"<p>(?:<br\s*/?>\s*)?{token_re}(?:\s*<br\s*/?>)?</p>"
            if re.search(wrapped_pattern, result):
                result = re.sub(wrapped_pattern, lambda _m, r=rendered: r, result)
                continue
            br_before_pattern = rf"<br\s*/?>\s*{token_re}"
            result = re.sub(br_before_pattern, lambda _m, r=rendered: r, result)
        result = result.replace(item.token, rendered)
    return result
