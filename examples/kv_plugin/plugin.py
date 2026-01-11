#!/usr/bin/env python3
"""
Example KV plugin implementation.

This demonstrates how to create a Python plugin compatible with go-plugin.
"""

import logging
import sys
from pathlib import Path

# Add parent directory to path to import go_plugin_py
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from go_plugin_py import PluginServer
import kv_pb2
import kv_pb2_grpc


class KVServicer(kv_pb2_grpc.KVServicer):
    """Simple in-memory key-value store implementation."""

    def __init__(self):
        self._store = {}
        self._logger = logging.getLogger(__name__)

    def Get(self, request, context):
        """Get a value by key."""
        self._logger.info(f"Get called with key: {request.key}")
        value = self._store.get(request.key, "")
        return kv_pb2.GetResponse(value=value)

    def Put(self, request, context):
        """Put a key-value pair."""
        self._logger.info(f"Put called with key: {request.key}, value: {request.value}")
        self._store[request.key] = request.value
        return kv_pb2.Empty()


def main():
    """Main entry point for the plugin."""
    # Create plugin server
    server = PluginServer(
        service_name="kv",
        app_protocol_version=1,
    )

    # Add KV service
    server.add_service(
        kv_pb2_grpc.add_KVServicer_to_server,
        KVServicer()
    )

    # Start serving (this blocks)
    server.serve()


if __name__ == "__main__":
    main()
