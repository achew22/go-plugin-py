# go-plugin-py

Python implementation of HashiCorp's [go-plugin](https://github.com/hashicorp/go-plugin) gRPC protocol. This library allows you to write plugins in Python that can be loaded and used by Go applications using the go-plugin system.

## Features

- ✅ Full gRPC protocol support
- ✅ Compatible with HashiCorp's go-plugin v1.6.0+
- ✅ Health check service (required by go-plugin)
- ✅ Controller service for graceful shutdown
- ✅ Stdio streaming support (optional)
- ✅ Broker service for multiplexed connections (optional)
- ✅ Easy-to-use plugin server API
- ✅ Comprehensive example with Go host for testing

## Installation

```bash
pip install -r requirements.txt
```

Or install the package:

```bash
pip install go-plugin-py
```

## Requirements

- Python 3.7+
- grpcio >= 1.50.0
- grpcio-tools >= 1.50.0
- grpcio-health-checking >= 1.50.0
- protobuf >= 4.21.0

## Quick Start

### 1. Define Your Plugin Interface

Create a `.proto` file for your plugin service:

```protobuf
syntax = "proto3";

package proto;

service KV {
    rpc Get(GetRequest) returns (GetResponse);
    rpc Put(PutRequest) returns (Empty);
}

message GetRequest {
    string key = 1;
}

message GetResponse {
    string value = 1;
}

message PutRequest {
    string key = 1;
    string value = 2;
}

message Empty {}
```

### 2. Generate Python Code

```bash
python3 -m grpc_tools.protoc \
    --proto_path=. \
    --python_out=. \
    --grpc_python_out=. \
    --pyi_out=. \
    your_service.proto
```

### 3. Implement Your Plugin

```python
#!/usr/bin/env python3
from go_plugin_py import PluginServer
import kv_pb2
import kv_pb2_grpc

class KVServicer(kv_pb2_grpc.KVServicer):
    def __init__(self):
        self._store = {}

    def Get(self, request, context):
        value = self._store.get(request.key, "")
        return kv_pb2.GetResponse(value=value)

    def Put(self, request, context):
        self._store[request.key] = request.value
        return kv_pb2.Empty()

def main():
    # Create plugin server
    server = PluginServer(
        service_name="kv",
        app_protocol_version=1,
    )

    # Add your service
    server.add_service(
        kv_pb2_grpc.add_KVServicer_to_server,
        KVServicer()
    )

    # Start serving (blocks until shutdown)
    server.serve()

if __name__ == "__main__":
    main()
```

### 4. Load Plugin from Go

```go
package main

import (
    "github.com/hashicorp/go-plugin"
    "your-module/proto"
)

var handshake = plugin.HandshakeConfig{
    ProtocolVersion:  1,
    MagicCookieKey:   "BASIC_PLUGIN",
    MagicCookieValue: "hello",
}

type KVPlugin struct {
    plugin.Plugin
}

func (p *KVPlugin) GRPCClient(ctx context.Context, broker *plugin.GRPCBroker, c *grpc.ClientConn) (interface{}, error) {
    return proto.NewKVClient(c), nil
}

func main() {
    client := plugin.NewClient(&plugin.ClientConfig{
        HandshakeConfig: handshake,
        Plugins: map[string]plugin.Plugin{
            "kv": &KVPlugin{},
        },
        Cmd: exec.Command("python3", "./plugin.py"),
        AllowedProtocols: []plugin.Protocol{plugin.ProtocolGRPC},
    })
    defer client.Kill()

    rpcClient, _ := client.Client()
    raw, _ := rpcClient.Dispense("kv")
    kv := raw.(proto.KVClient)

    // Use your plugin!
    kv.Put(context.Background(), &proto.PutRequest{
        Key:   "hello",
        Value: "world",
    })
}
```

## API Reference

### PluginServer

The main class for creating a go-plugin compatible gRPC server.

```python
from go_plugin_py import PluginServer

server = PluginServer(
    service_name="my_plugin",       # Service name for health checks
    app_protocol_version=1,          # Your application protocol version
    host="127.0.0.1",                # Host to bind to
    port=0,                          # Port (0 = auto-select)
    max_workers=10,                  # Max gRPC worker threads
    enable_stdio_stream=False,       # Enable stdout/stderr streaming
    enable_broker=False,             # Enable connection brokering
)

# Add your custom gRPC service
server.add_service(
    add_servicer_fn,  # Function like add_MyServiceServicer_to_server
    servicer          # Your servicer implementation
)

# Start serving (blocks until shutdown)
server.serve()
```

### Methods

- `add_service(add_servicer_fn, servicer)` - Add a custom gRPC service to the plugin
- `serve()` - Start the plugin server (blocking)
- `serve_async()` - Start the plugin server asynchronously (returns ready event)

## How It Works

### The go-plugin Handshake Protocol

When a plugin starts, it must output a handshake line to stdout:

```
CORE-PROTOCOL-VERSION|APP-PROTOCOL-VERSION|NETWORK-TYPE|NETWORK-ADDR|PROTOCOL
```

Example:
```
1|1|tcp|127.0.0.1:12345|grpc
```

The `PluginServer` class handles this automatically:

1. Creates a gRPC server on an available port
2. Registers all required services (health, controller, stdio, broker)
3. Outputs the handshake to stdout
4. Sets health status to SERVING
5. Waits for shutdown signal

### Required Services

The go-plugin protocol requires certain gRPC services to be implemented:

#### 1. Health Service (REQUIRED)

The health check service is used by the host to monitor plugin health. The plugin MUST register a health service with service name "plugin" and set its status to SERVING.

**Automatically handled by PluginServer** ✅

#### 2. Controller Service (REQUIRED)

Handles lifecycle operations like graceful shutdown.

**Automatically handled by PluginServer** ✅

#### 3. Stdio Service (OPTIONAL)

Streams stdout and stderr from the plugin back to the host. Enable with `enable_stdio_stream=True`.

#### 4. Broker Service (OPTIONAL)

Handles multiplexed connections for advanced use cases. Enable with `enable_broker=True`.

## Example

A complete example is provided in `examples/kv_plugin/`:

```bash
# Test the Python plugin with the Go host
cd examples/kv_plugin
go run host.go
```

Expected output:
```
Testing Put operation...
✓ Put succeeded
Testing Get operation...
✓ Get succeeded: hello = world
Testing Get with non-existent key...
✓ Get succeeded: nonexistent = '' (empty as expected)
Testing multiple operations...
✓ Multiple operations succeeded

=== All tests passed! ===
```

## Development

### Generate Protocol Buffers

To regenerate the internal protocol buffer files:

```bash
python3 generate_protos.py
```

This generates Python code from the proto definitions in `go_plugin_py/proto/`.

### Project Structure

```
go-plugin-py/
├── go_plugin_py/
│   ├── __init__.py
│   ├── plugin_server.py       # Main PluginServer class
│   ├── internal/
│   │   └── services.py         # Internal service implementations
│   └── proto/                  # Protocol buffer definitions
│       ├── common.proto
│       ├── grpc_broker.proto
│       ├── grpc_controller.proto
│       └── grpc_stdio.proto
├── examples/
│   └── kv_plugin/              # Example KV plugin with Go host
│       ├── plugin.py           # Python plugin implementation
│       ├── host.go             # Go host for testing
│       └── kv.proto            # Plugin service definition
├── setup.py
├── requirements.txt
└── README.md
```

## Protocol Details

### Core Protocol Version

The current core protocol version is **1**. This is the go-plugin framework version and must match between host and plugin.

### App Protocol Version

You can define your own application protocol version to handle compatibility between different versions of your plugin interface. Increment this when you make breaking changes to your plugin API.

### Network Types

- `tcp` - TCP network connection (most common)
- `unix` - Unix domain socket (platform-specific)

## Troubleshooting

### Plugin won't start

- Ensure Python 3.7+ is installed
- Check that all dependencies are installed: `pip install -r requirements.txt`
- Make your plugin executable: `chmod +x plugin.py`

### Health check failures

The health service is REQUIRED and must be registered with service name "plugin". PluginServer handles this automatically.

### Import errors in generated code

If you see `ImportError: attempted relative import with no known parent package`:
- Generated protobuf files use absolute imports when run as scripts
- Regenerate with: `python3 -m grpc_tools.protoc ...`
- Don't modify the import statements in the generated files for standalone plugins

### Connection refused

- Check that the plugin outputs the handshake line to stdout
- Ensure no other output goes to stdout before the handshake
- Use stderr for logging: `logging.basicConfig(stream=sys.stderr)`

## Credits

This implementation is based on HashiCorp's [go-plugin](https://github.com/hashicorp/go-plugin) and follows the protocol specification documented in the official repository.

## License

Mozilla Public License 2.0 (MPL-2.0) - same as go-plugin

## Contributing

Contributions are welcome! Please ensure:

1. All tests pass with the Go host
2. Code follows Python best practices
3. Documentation is updated for new features

## Resources

- [go-plugin Documentation](https://github.com/hashicorp/go-plugin)
- [go-plugin Protocol Internals](https://github.com/hashicorp/go-plugin/blob/main/docs/internals.md)
- [Writing Non-Go Plugins Guide](https://github.com/hashicorp/go-plugin/blob/main/docs/guide-plugin-write-non-go.md)
- [gRPC Health Checking Protocol](https://github.com/grpc/grpc/blob/master/doc/health-checking.md)
