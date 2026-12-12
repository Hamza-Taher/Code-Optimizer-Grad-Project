"""Resolve ecosystem adapter implementation."""

from __future__ import annotations

from optimization.ecosystems import Ecosystem
from optimization.sandbox.adapters.base import EcosystemAdapter
from optimization.sandbox.adapters.dotnet import DotnetAdapter
from optimization.sandbox.adapters.java import JavaAdapter
from optimization.sandbox.adapters.node import NodeAdapter
from optimization.sandbox.adapters.python import PythonAdapter

_REGISTRY: dict[str, EcosystemAdapter] = {
    "python": PythonAdapter(),
    "node": NodeAdapter(),
    "java": JavaAdapter(),
    "dotnet": DotnetAdapter(),
}


def get_adapter(ecosystem: Ecosystem) -> EcosystemAdapter:
    if ecosystem in _REGISTRY:
        return _REGISTRY[ecosystem]
    return _REGISTRY["python"]