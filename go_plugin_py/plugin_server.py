"""
Plugin server implementation for go-plugin protocol.

This module provides the PluginServer class which handles the go-plugin
handshake protocol and manages the gRPC server with all required services.
"""

import logging
import os
import signal
import socket
import sys
import threading
from concurrent import futures
from typing import Callable, Dict, Optional

import grpc
from grpc_health.v1 import health_pb2_grpc

from .internal.services import (
    BrokerServicer,
    ControllerServicer,
    HealthServicer,
    StdioServicer,
)
from .proto import grpc_broker_pb2_grpc
from .proto import grpc_controller_pb2_grpc
from .proto import grpc_stdio_pb2_grpc


logger = logging.getLogger(__name__)


class PluginServer:
    """
    Go-plugin gRPC server implementation.

    This class manages the plugin lifecycle, handshake protocol, and all
    required internal services (health, stdio, controller, broker).

    Example:
        ```python
        from go_plugin_py import PluginServer
        import my_service_pb2_grpc

        # Create your service implementation
        class MyServiceImpl(my_service_pb2_grpc.MyServiceServicer):
            def MyMethod(self, request, context):
                return MyResponse(result="Hello!")

        # Create and configure plugin server
        server = PluginServer(
            service_name="my_plugin",
            app_protocol_version=1
        )

        # Add your custom service
        server.add_service(
            my_service_pb2_grpc.add_MyServiceServicer_to_server,
            MyServiceImpl()
        )

        # Start serving (this blocks)
        server.serve()
        ```
    """

    CORE_PROTOCOL_VERSION = 1

    def __init__(
        self,
        service_name: str = "plugin",
        app_protocol_version: int = 1,
        host: str = "127.0.0.1",
        port: int = 0,  # 0 means auto-select
        max_workers: int = 10,
        enable_stdio_stream: bool = False,
        enable_broker: bool = False,
    ):
        """
        Initialize the plugin server.

        Args:
            service_name: Name of the plugin service (used for health checks)
            app_protocol_version: Application protocol version
            host: Host to bind to (default: 127.0.0.1)
            port: Port to bind to (0 for auto-select)
            max_workers: Maximum number of worker threads
            enable_stdio_stream: Enable stdout/stderr streaming
            enable_broker: Enable connection brokering
        """
        self.service_name = service_name
        self.app_protocol_version = app_protocol_version
        self.host = host
        self.port = port
        self.max_workers = max_workers
        self.enable_stdio_stream = enable_stdio_stream
        self.enable_broker = enable_broker

        # Services
        self._health_servicer = HealthServicer()
        self._controller_servicer = ControllerServicer(
            shutdown_callback=self._shutdown
        )
        self._stdio_servicer = StdioServicer() if enable_stdio_stream else None
        self._broker_servicer = BrokerServicer() if enable_broker else None

        # gRPC server
        self._server: Optional[grpc.Server] = None
        self._actual_port: Optional[int] = None
        self._shutdown_event = threading.Event()
        self._custom_services = []

    def add_service(
        self,
        add_servicer_fn: Callable,
        servicer: object
    ):
        """
        Add a custom gRPC service to the server.

        Args:
            add_servicer_fn: Function to add servicer to server
                (e.g., add_MyServiceServicer_to_server)
            servicer: The servicer implementation instance
        """
        self._custom_services.append((add_servicer_fn, servicer))

    def _find_available_port(self) -> int:
        """Find an available port if port is 0."""
        if self.port != 0:
            return self.port

        # Create a temporary socket to find an available port
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((self.host, 0))
            s.listen(1)
            port = s.getsockname()[1]
            return port

    def _setup_server(self):
        """Set up the gRPC server with all services."""
        # Create server
        self._server = grpc.server(
            futures.ThreadPoolExecutor(max_workers=self.max_workers)
        )

        # Add health service (REQUIRED)
        health_pb2_grpc.add_HealthServicer_to_server(
            self._health_servicer, self._server
        )

        # Add controller service (REQUIRED)
        grpc_controller_pb2_grpc.add_GRPCControllerServicer_to_server(
            self._controller_servicer, self._server
        )

        # Add stdio service (optional)
        if self._stdio_servicer:
            grpc_stdio_pb2_grpc.add_GRPCStdioServicer_to_server(
                self._stdio_servicer, self._server
            )

        # Add broker service (optional)
        if self._broker_servicer:
            grpc_broker_pb2_grpc.add_GRPCBrokerServicer_to_server(
                self._broker_servicer, self._server
            )

        # Add custom services
        for add_servicer_fn, servicer in self._custom_services:
            add_servicer_fn(servicer, self._server)

        # Find available port and bind
        self._actual_port = self._find_available_port()
        bind_address = f"{self.host}:{self._actual_port}"
        self._server.add_insecure_port(bind_address)

        logger.info(f"Plugin server configured on {bind_address}")

    def _output_handshake(self):
        """
        Output the go-plugin handshake to stdout.

        Format: CORE-PROTOCOL-VERSION|APP-PROTOCOL-VERSION|NETWORK-TYPE|NETWORK-ADDR|PROTOCOL
        """
        handshake = (
            f"{self.CORE_PROTOCOL_VERSION}|"
            f"{self.app_protocol_version}|"
            f"tcp|"
            f"{self.host}:{self._actual_port}|"
            f"grpc\n"
        )

        # Write to stdout and flush immediately
        # This MUST happen before any other output
        sys.stdout.write(handshake)
        sys.stdout.flush()

        logger.debug(f"Handshake sent: {handshake.strip()}")

    def _setup_signal_handlers(self):
        """Set up signal handlers for graceful shutdown."""
        def signal_handler(signum, frame):
            logger.info(f"Received signal {signum}, shutting down...")
            self._shutdown()

        signal.signal(signal.SIGTERM, signal_handler)
        signal.signal(signal.SIGINT, signal_handler)

    def _shutdown(self):
        """Gracefully shutdown the plugin server."""
        if self._shutdown_event.is_set():
            return

        logger.info("Shutting down plugin server...")
        self._shutdown_event.set()

        # Set health to NOT_SERVING
        self._health_servicer.set_not_serving()

        # Stop stdio streaming
        if self._stdio_servicer:
            self._stdio_servicer.stop()

        # Stop server
        if self._server:
            self._server.stop(grace=5)

    def serve(self):
        """
        Start serving the plugin.

        This method:
        1. Sets up the gRPC server
        2. Outputs the handshake to stdout
        3. Sets health status to SERVING
        4. Blocks until shutdown

        This is a blocking call that will run until the plugin is shutdown.
        """
        # Set up logging if not already configured
        if not logging.getLogger().handlers:
            logging.basicConfig(
                level=logging.INFO,
                format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                stream=sys.stderr  # Log to stderr to avoid interfering with handshake
            )

        logger.info("Starting plugin server...")

        # Set up server
        self._setup_server()

        # Start server
        self._server.start()

        # Output handshake to stdout
        self._output_handshake()

        # Set health status to SERVING
        self._health_servicer.set_serving()

        # Set up signal handlers
        self._setup_signal_handlers()

        logger.info("Plugin server is ready and serving")

        # Wait for shutdown
        try:
            self._shutdown_event.wait()
        except KeyboardInterrupt:
            logger.info("Received keyboard interrupt")
            self._shutdown()

        logger.info("Plugin server stopped")

    def serve_async(self):
        """
        Start serving the plugin asynchronously.

        Returns a threading.Event that will be set when the server is ready.
        """
        ready_event = threading.Event()

        def run():
            self._setup_server()
            self._server.start()
            self._output_handshake()
            self._health_servicer.set_serving()
            ready_event.set()
            self._shutdown_event.wait()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()

        return ready_event
