"""
Internal gRPC service implementations required by go-plugin protocol.
"""

import logging
import queue
import sys
import threading
from typing import Iterator

import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc

from ..proto import common_pb2
from ..proto import grpc_broker_pb2, grpc_broker_pb2_grpc
from ..proto import grpc_controller_pb2_grpc
from ..proto import grpc_stdio_pb2, grpc_stdio_pb2_grpc


logger = logging.getLogger(__name__)


class HealthServicer(health.HealthServicer):
    """
    Health check service implementation.

    This is REQUIRED by go-plugin and must be registered with service name "plugin".
    The go-plugin host will use this to monitor plugin health.
    """

    def __init__(self):
        super().__init__()
        self._shutdown = False

    def set_serving(self):
        """Set the plugin status to SERVING."""
        self.set("plugin", health_pb2.HealthCheckResponse.SERVING)

    def set_not_serving(self):
        """Set the plugin status to NOT_SERVING."""
        self.set("plugin", health_pb2.HealthCheckResponse.NOT_SERVING)


class StdioServicer(grpc_stdio_pb2_grpc.GRPCStdioServicer):
    """
    Stdio streaming service implementation.

    Streams stdout and stderr from the plugin back to the host.
    """

    def __init__(self, buffer_size: int = 1024):
        self._buffer_size = buffer_size
        self._stdout_queue = queue.Queue()
        self._stderr_queue = queue.Queue()
        self._active = False
        self._lock = threading.Lock()

    def StreamStdio(self, request, context):
        """
        Stream stdio data to the host.

        This is a server-streaming RPC that continuously sends stdout/stderr
        chunks to the host process.
        """
        self._active = True
        logger.debug("Starting stdio stream")

        try:
            while self._active and context.is_active():
                # Check for stdout data
                try:
                    data = self._stdout_queue.get(timeout=0.1)
                    yield grpc_stdio_pb2.StdioData(
                        channel=grpc_stdio_pb2.StdioData.STDOUT,
                        data=data
                    )
                except queue.Empty:
                    pass

                # Check for stderr data
                try:
                    data = self._stderr_queue.get(timeout=0.1)
                    yield grpc_stdio_pb2.StdioData(
                        channel=grpc_stdio_pb2.StdioData.STDERR,
                        data=data
                    )
                except queue.Empty:
                    pass

        except Exception as e:
            logger.error(f"Error in stdio stream: {e}")
            context.abort(grpc.StatusCode.INTERNAL, str(e))
        finally:
            self._active = False
            logger.debug("Stdio stream ended")

    def write_stdout(self, data: bytes):
        """Write data to stdout stream."""
        if self._active:
            self._stdout_queue.put(data)

    def write_stderr(self, data: bytes):
        """Write data to stderr stream."""
        if self._active:
            self._stderr_queue.put(data)

    def stop(self):
        """Stop the stdio streaming."""
        self._active = False


class ControllerServicer(grpc_controller_pb2_grpc.GRPCControllerServicer):
    """
    Controller service implementation.

    Handles plugin lifecycle operations like shutdown.
    """

    def __init__(self, shutdown_callback=None):
        self._shutdown_callback = shutdown_callback

    def Shutdown(self, request, context):
        """
        Handle shutdown request from host.

        This is called by the host when it wants to gracefully shutdown the plugin.
        """
        logger.info("Received shutdown request")

        if self._shutdown_callback:
            try:
                self._shutdown_callback()
            except Exception as e:
                logger.error(f"Error in shutdown callback: {e}")
                context.abort(grpc.StatusCode.INTERNAL, str(e))

        return common_pb2.Empty()


class BrokerServicer(grpc_broker_pb2_grpc.GRPCBrokerServicer):
    """
    Broker service implementation.

    Handles multiplexed connection brokering between plugin and host.
    This allows multiple logical connections over a single physical connection.
    """

    def __init__(self):
        self._streams = {}
        self._lock = threading.Lock()

    def StartStream(self, request_iterator, context):
        """
        Start a bidirectional stream for connection brokering.

        This is used to establish multiplexed connections identified by service_id.
        """
        logger.debug("Starting broker stream")

        try:
            for conn_info in request_iterator:
                logger.debug(f"Received broker connection info: service_id={conn_info.service_id}")

                # Store the connection info
                with self._lock:
                    self._streams[conn_info.service_id] = conn_info

                # Send acknowledgment
                yield grpc_broker_pb2.ConnInfo(
                    service_id=conn_info.service_id,
                    network=conn_info.network,
                    address=conn_info.address,
                    knock=grpc_broker_pb2.ConnInfo.Knock(success=True)
                )

        except Exception as e:
            logger.error(f"Error in broker stream: {e}")
            context.abort(grpc.StatusCode.INTERNAL, str(e))
        finally:
            logger.debug("Broker stream ended")

    def get_connection(self, service_id: int):
        """Get connection info for a given service ID."""
        with self._lock:
            return self._streams.get(service_id)
