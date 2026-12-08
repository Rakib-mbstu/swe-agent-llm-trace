"""Tree-sitter index of Python functions: qualified name, span and the calls each one makes."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import tree_sitter_python as tspython
from tree_sitter import Language, Parser

PARSER = Parser(Language(tspython.language()))


@dataclass
class Func:
    qname: str
    name: str
    cls: str | None
    file: str
    start: int
    end: int
    is_fixture: bool = False
    calls: list[tuple[str, str, int]] = field(default_factory=list)  # (receiver, name, line)

    @property
    def n_lines(self) -> int:
        return self.end - self.start + 1


def _text(node, src: bytes) -> str:
    return src[node.start_byte:node.end_byte].decode()


def parse_file(path: Path, rel: str) -> list[Func]:
    src = path.read_bytes()
    tree = PARSER.parse(src)
    funcs: list[Func] = []

    def walk(node, cls, owner, prefix, fixture=False):
        if node.type == "class_definition":
            cname = _text(node.child_by_field_name("name"), src)
            body = node.child_by_field_name("body")
            for ch in body.children:
                walk(ch, cname, owner, f"{prefix}{cname}.")
            return
        if node.type == "decorated_definition":
            decos = " ".join(_text(d, src) for d in node.children if d.type == "decorator")
            walk(node.child_by_field_name("definition"), cls, owner, prefix, "fixture" in decos)
            return
        if node.type == "function_definition":
            name = _text(node.child_by_field_name("name"), src)
            f = Func(f"{prefix}{name}", name, cls, rel, node.start_point[0] + 1, node.end_point[0] + 1, fixture)
            funcs.append(f)
            for ch in node.child_by_field_name("body").children:
                walk(ch, None, f, f"{prefix}{name}.<locals>.")
            return
        if node.type == "call" and owner is not None:
            fn = node.child_by_field_name("function")
            line = node.start_point[0] + 1
            if fn.type == "identifier":
                owner.calls.append(("", _text(fn, src), line))
            elif fn.type == "attribute":
                owner.calls.append((_text(fn.child_by_field_name("object"), src),
                                    _text(fn.child_by_field_name("attribute"), src), line))
        for ch in node.children:
            walk(ch, cls, owner, prefix)

    walk(tree.root_node, None, None, "")
    return funcs


class Index:
    def __init__(self, repo: Path, package: str = "sweagent"):
        self.repo = repo
        self.funcs: list[Func] = []
        for p in sorted((repo / package).rglob("*.py")):
            self.funcs += parse_file(p, str(p.relative_to(repo)))
        self.by_name: dict[str, list[Func]] = {}
        self.by_file: dict[str, list[Func]] = {}
        for f in self.funcs:
            self.by_name.setdefault(f.name, []).append(f)
            self.by_file.setdefault(f.file, []).append(f)

    def enclosing(self, file: str, line: int) -> Func | None:
        """Innermost function whose span contains the line."""
        best = None
        for f in self.by_file.get(file, []):
            if f.start <= line <= f.end and (best is None or f.start >= best.start):
                best = f
        return best
