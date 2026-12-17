"""Minimal S-expression reader/writer for KiCad files (stdlib only).

Adapted from hardware/core-board/tools/sexp.py.
"""


class Sym(str):
    """Unquoted atom (keyword or number) as opposed to a quoted string."""


def parse(text):
    """Parse one S-expression document into nested lists of Sym/str.

    Raises ValueError on unbalanced parentheses, unterminated strings, or
    trailing/empty top-level expressions.
    """
    pos = 0
    n = len(text)
    stack = [[]]
    while pos < n:
        c = text[pos]
        if c in " \t\r\n":
            pos += 1
        elif c == "(":
            stack.append([])
            pos += 1
        elif c == ")":
            if len(stack) == 1:
                raise ValueError("unexpected ')' at offset %d" % pos)
            node = stack.pop()
            stack[-1].append(node)
            pos += 1
        elif c == '"':
            start = pos
            pos += 1
            buf = []
            while True:
                if pos >= n:
                    raise ValueError("unterminated string starting at offset %d" % start)
                ch = text[pos]
                if ch == "\\":
                    if pos + 1 >= n:
                        raise ValueError("dangling escape at offset %d" % pos)
                    nxt = text[pos + 1]
                    buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
                    pos += 2
                    continue
                if ch == '"':
                    pos += 1
                    break
                buf.append(ch)
                pos += 1
            stack[-1].append("".join(buf))
        else:
            start = pos
            while pos < n and text[pos] not in ' \t\r\n()"':
                pos += 1
            stack[-1].append(Sym(text[start:pos]))
    if len(stack) != 1:
        raise ValueError("unclosed '(' (%d unclosed)" % (len(stack) - 1))
    if len(stack[0]) != 1:
        raise ValueError("expected 1 top-level S-expression, got %d" % len(stack[0]))
    return stack[0][0]


def q(s):
    """Quote a Python string for KiCad output."""
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def dump(node, indent=0):
    """Serialize nested lists back to KiCad-style text (tabs, one list per line)."""
    tab = "\t" * indent
    if not isinstance(node, list):
        return tab + (node if isinstance(node, Sym) else q(node))
    if all(not isinstance(x, list) for x in node):
        return tab + "(" + " ".join(x if isinstance(x, Sym) else q(x) for x in node) + ")"
    head = []
    i = 0
    while i < len(node) and not isinstance(node[i], list):
        x = node[i]
        head.append(x if isinstance(x, Sym) else q(x))
        i += 1
    lines = [tab + "(" + " ".join(head)]
    for x in node[i:]:
        lines.append(dump(x, indent + 1))
    lines.append(tab + ")")
    return "\n".join(lines)


def find(node, key):
    """First child list whose head equals key."""
    for x in node:
        if isinstance(x, list) and x and x[0] == key:
            return x
    return None


def find_all(node, key):
    """All child lists whose head equals key."""
    return [x for x in node if isinstance(x, list) and x and x[0] == key]
