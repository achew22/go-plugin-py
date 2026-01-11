"""
go-plugin-py: Python implementation of HashiCorp's go-plugin gRPC protocol.

This package provides a plugin server implementation for creating Python plugins
that are compatible with HashiCorp's go-plugin system.
"""

__version__ = "0.1.0"

from .plugin_server import PluginServer

__all__ = ["PluginServer", "__version__"]
