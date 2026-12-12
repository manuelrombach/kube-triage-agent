"""Deterministic, dependency-free syntax checks for PromQL / LogQL.

Not a full parser: it catches the mistakes LLMs actually make (unbalanced brackets or quotes,
bad label matchers, empty selectors, invalid durations, dangling operators).
"""

import re

_DURATION = re.compile(r"^(\d+(ms|s|m|h|d|w|y))+$")
_MATCHER = re.compile(r'^\s*[a-zA-Z_][a-zA-Z0-9_]*\s*(=~|!~|!=|=)\s*"(?:[^"\\]|\\.)*"\s*$')
_PAIRS = {")": "(", "]": "[", "}": "{"}


def _balanced(query: str) -> str | None:
    stack: list[str] = []
    quote: str | None = None
    escaped = False
    for ch in query:
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\" and quote != "`":
                escaped = True
            elif ch == quote:
                quote = None
        elif ch in "\"'`":
            quote = ch
        elif ch in "([{":
            stack.append(ch)
        elif ch in _PAIRS and (not stack or stack.pop() != _PAIRS[ch]):
            return f"unbalanced '{ch}'"
    if quote:
        return "unterminated string"
    return f"unclosed '{stack[-1]}'" if stack else None


def _strip_strings(query: str) -> str:
    return re.sub(r'"(?:[^"\\]|\\.)*"|`[^`]*`', '""', query)


def _selector_errors(query: str) -> list[str]:
    errors = []
    for body in re.findall(r"\{([^{}]*)\}", query):
        if not body.strip():
            errors.append("empty selector {}")
            continue
        matchers = re.split(r',(?=(?:[^"]*"[^"]*")*[^"]*$)', body.strip().rstrip(","))
        errors += [f"bad label matcher: {m.strip()!r}" for m in matchers if not _MATCHER.match(m)]
    return errors


def _common_errors(query: str) -> list[str]:
    if not query.strip():
        return ["empty query"]
    if (err := _balanced(query)) is not None:
        return [err]
    stripped = _strip_strings(query).strip()
    errors = _selector_errors(query)
    errors += [
        f"bad duration: {d!r}"
        for d in re.findall(r"\[([^\]:]*)(?::[^\]]*)?\]", stripped)
        if not _DURATION.match(d.strip())
    ]
    if re.search(r"(^|[+\-*/%^(,])\s*$|^\s*[*/%^]", stripped) or re.search(
        r"[+\-*/%^]\s*\)", stripped
    ):
        errors.append("dangling operator")
    return errors


def promql_errors(query: str) -> list[str]:
    errors = _common_errors(query)
    stripped = _strip_strings(query)
    if not errors and not re.search(r"[a-zA-Z_:][a-zA-Z0-9_:]*", stripped):
        errors.append("no metric or function found")
    return errors


def logql_errors(query: str) -> list[str]:
    errors = _common_errors(query)
    if not errors and "{" not in query:
        errors.append("LogQL needs at least one stream selector {...}")
    return errors
