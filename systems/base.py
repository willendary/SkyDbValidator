# -*- coding: utf-8 -*-
"""Abstract plugin interface and registry for SkyDbValidator."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Optional

from core.firebird import FirebirdManager
from core.models import DatabaseTarget, SystemProfile
from core.updater import UpdateEngine

ProgressCallback = Optional[Callable[[str, float], None]]


class SystemPlugin(ABC):
    id: str = "base"
    name: str = "Base"
    description: str = ""
    supports_shadow_replay: bool = True
    supports_origin_simulator: bool = True

    def list_scenarios(self, profile: Optional[SystemProfile] = None) -> list[dict[str, str]]:
        return []

    @abstractmethod
    def run_shadow_replay(
        self,
        fb_mgr: FirebirdManager,
        updater: UpdateEngine,
        db: DatabaseTarget,
        profile: SystemProfile,
        progress_cb: ProgressCallback = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def run_origin_simulator(
        self,
        fb_mgr: FirebirdManager,
        updater: UpdateEngine,
        db: DatabaseTarget,
        profile: SystemProfile,
        selected_scenarios: Optional[list[str]] = None,
        progress_cb: ProgressCallback = None,
    ) -> dict[str, Any]:
        raise NotImplementedError


class PluginRegistry:
    _plugins: dict[str, SystemPlugin] = {}

    @classmethod
    def register(cls, plugin: SystemPlugin) -> None:
        cls._plugins[plugin.id] = plugin

    @classmethod
    def get(cls, plugin_id: str) -> SystemPlugin:
        _ensure_builtins_loaded()
        if plugin_id in cls._plugins:
            return cls._plugins[plugin_id]
        return cls._plugins["generic"]

    @classmethod
    def list_plugins(cls) -> list[SystemPlugin]:
        _ensure_builtins_loaded()
        return list(cls._plugins.values())


_LOADED = False


def _ensure_builtins_loaded() -> None:
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    from systems.financeiro.plugin import FinanceiroPlugin
    from systems.generic.plugin import GenericPlugin

    PluginRegistry.register(FinanceiroPlugin())
    PluginRegistry.register(GenericPlugin())
