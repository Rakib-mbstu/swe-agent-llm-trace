"""Tree-sitter index of Python functions: qualified name and span."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import tree_sitter_python as tspython
from tree_sitter import Language, Parser

PARSER = Parser(Language(tspython.language()))


@dataclass
class Func:
    qname: str
    file: str
    start: int
    end: int

    @property
    def n_lines(self) -> int:
        return self.end - self.start + 1


def _text(node, src: bytes) -> str:
    return src[node.start_byte:node.end_byte].decode()


def parse_file(path: Path, rel: str) -> list[Func]:
    src = path.read_bytes()
    tree = PARSER.parse(src)
    funcs: list[Func] = []

    def walk(node, prefix):
        if node.type == "class_definition":
            cname = _text(node.child_by_field_name("name"), src)
            for ch in node.child_by_field_name("body").children:
                walk(ch, f"{prefix}{cname}.")
            return
        if node.type == "decorated_definition":
            walk(node.child_by_field_name("definition"), prefix)
            return
        if node.type == "function_definition":
            name = _text(node.child_by_field_name("name"), src)
            funcs.append(Func(f"{prefix}{name}", rel, node.start_point[0] + 1, node.end_point[0] + 1))
            for ch in node.child_by_field_name("body").children:
                walk(ch, f"{prefix}{name}.<locals>.")
            return
        for ch in node.children:
            walk(ch, prefix)

    walk(tree.root_node, "")
    return funcs


class Index:
    def __init__(self, repo: Path, package: str = "sweagent"):
        self.by_file: dict[str, list[Func]] = {}
        for p in sorted((repo / package).rglob("*.py")):
            rel = str(p.relative_to(repo))
            self.by_file[rel] = parse_file(p, rel)

    def enclosing(self, file: str, line: int) -> Func | None:
        """Innermost function whose span contains the line."""
        best = None
        for f in self.by_file.get(file, []):
            if f.start <= line <= f.end and (best is None or f.start >= best.start):
                best = f
        return best
