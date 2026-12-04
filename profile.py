from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Risk:
    pattern: str
    score: float = 0.5
    reasons: list[str] = field(default_factory=list)

    @classmethod
    def from_item(cls, item: Any) -> Risk:
        if isinstance(item, Risk):
            return item
        if isinstance(item, str):
            return cls(pattern=item, score=0.6)
        if isinstance(item, dict):
            return cls(
                pattern=str(item["pattern"]),
                score=float(item.get("score", 0.5)),
                reasons=[str(r) for r in item.get("reasons", [])],
            )
        raise ValueError(f"invalid risk entry: {item!r}")


def _cmd(val: Any) -> list[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x) for x in val]
    if isinstance(val, str):
        return shlex.split(val)
    raise ValueError(f"invalid command: {val!r}")


@dataclass
class Profile:
    language: str
    test_cmd: list[str]
    build_cmd: list[str] = field(default_factory=list)
    setup_cmd: list[str] = field(default_factory=list)
    timeout_s: int = 300
    skip_globs: list[str] = field(default_factory=list)
    test_paths: list[str] = field(default_factory=list)
    risks: list[Risk] = field(default_factory=list)
    risky_modules: list[str] = field(default_factory=list)
    entry_points: list[str] = field(default_factory=list)
    injection_files: list[str] = field(default_factory=list)
    id: str = "main"
    fingerprint: str | None = None

    def __post_init__(self) -> None:
        self.language = self.language.strip().lower()
        self.test_cmd = _cmd(self.test_cmd)
        self.build_cmd = _cmd(self.build_cmd)
        self.setup_cmd = _cmd(self.setup_cmd)
        if not self.test_cmd:
            raise ValueError("test_cmd is required")
        existing = {r.pattern for r in self.risks}
        for mod in self.risky_modules:
            if mod not in existing:
                self.risks.append(Risk(pattern=mod, score=0.7, reasons=["risky_modules"]))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Profile:
        recipe = data.get("build_recipe") or {}
        test_cmd = _cmd(data.get("test_cmd") or recipe.get("test_cmd"))
        build_cmd = _cmd(data.get("build_cmd") or recipe.get("build_cmd"))
        setup_cmd = _cmd(data.get("setup_cmd") or recipe.get("setup_cmd"))
        raw_risks = [Risk.from_item(r) for r in data.get("risks", [])]
        risky_modules = [str(m) for m in data.get("risky_modules", [])]
        return cls(
            language=str(data.get("language", "")),
            test_cmd=test_cmd,
            build_cmd=build_cmd,
            setup_cmd=setup_cmd,
            timeout_s=int(data.get("timeout_s", recipe.get("timeout_s", 300))),
            skip_globs=[str(g) for g in data.get("skip_globs", [])],
            test_paths=[str(p) for p in data.get("test_paths", [])],
            risks=raw_risks,
            risky_modules=risky_modules,
            entry_points=[str(e) for e in data.get("entry_points", [])],
            injection_files=[str(f) for f in data.get("injection_files", [])],
            id=str(data.get("id", "main")),
            fingerprint=data.get("fingerprint"),
        )