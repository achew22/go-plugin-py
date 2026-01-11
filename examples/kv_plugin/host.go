package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"os/exec"
	"path/filepath"

	"github.com/achew22/go-plugin-py/examples/kv_plugin/proto"
	"github.com/hashicorp/go-hclog"
	"github.com/hashicorp/go-plugin"
	"google.golang.org/grpc"
)

// Handshake is a common handshake that is shared between plugin and host.
var handshake = plugin.HandshakeConfig{
	ProtocolVersion:  1,
	MagicCookieKey:   "BASIC_PLUGIN",
	MagicCookieValue: "hello",
}

// KVPlugin is the implementation of plugin.GRPCPlugin
type KVPlugin struct {
	plugin.Plugin
	Impl proto.KVClient
}

func (p *KVPlugin) GRPCServer(broker *plugin.GRPCBroker, s *grpc.Server) error {
	// Not used - this is a client-only implementation
	return nil
}

func (p *KVPlugin) GRPCClient(ctx context.Context, broker *plugin.GRPCBroker, c *grpc.ClientConn) (interface{}, error) {
	return proto.NewKVClient(c), nil
}

func main() {
	// Get the path to the plugin executable
	pluginPath, err := filepath.Abs("./plugin.py")
	if err != nil {
		log.Fatal(err)
	}

	// Check if plugin exists
	if _, err := os.Stat(pluginPath); os.IsNotExist(err) {
		log.Fatalf("Plugin not found at: %s", pluginPath)
	}

	log.Printf("Starting plugin from: %s", pluginPath)

	// Create an exec.Cmd for the plugin
	cmd := exec.Command("python3", pluginPath)

	// Create a logger
	logger := hclog.New(&hclog.LoggerOptions{
		Name:   "plugin",
		Output: os.Stderr,
		Level:  hclog.Debug,
	})

	// We're a host. Start by launching the plugin process.
	client := plugin.NewClient(&plugin.ClientConfig{
		HandshakeConfig: handshake,
		Plugins: map[string]plugin.Plugin{
			"kv": &KVPlugin{},
		},
		Cmd:              cmd,
		AllowedProtocols: []plugin.Protocol{plugin.ProtocolGRPC},
		Logger:           logger,
	})
	defer client.Kill()

	// Connect via RPC
	rpcClient, err := client.Client()
	if err != nil {
		log.Fatal(err)
	}

	// Request the plugin
	raw, err := rpcClient.Dispense("kv")
	if err != nil {
		log.Fatal(err)
	}

	// We should have a KV store now! This feels like a normal interface
	// implementation but is in fact over an RPC connection.
	kv := raw.(proto.KVClient)

	// Test Put
	log.Println("Testing Put operation...")
	_, err = kv.Put(context.Background(), &proto.PutRequest{
		Key:   "hello",
		Value: "world",
	})
	if err != nil {
		log.Fatalf("Put failed: %v", err)
	}
	log.Println("✓ Put succeeded")

	// Test Get
	log.Println("Testing Get operation...")
	resp, err := kv.Get(context.Background(), &proto.GetRequest{
		Key: "hello",
	})
	if err != nil {
		log.Fatalf("Get failed: %v", err)
	}
	log.Printf("✓ Get succeeded: hello = %s", resp.Value)

	// Test Get with non-existent key
	log.Println("Testing Get with non-existent key...")
	resp, err = kv.Get(context.Background(), &proto.GetRequest{
		Key: "nonexistent",
	})
	if err != nil {
		log.Fatalf("Get failed: %v", err)
	}
	log.Printf("✓ Get succeeded: nonexistent = '%s' (empty as expected)", resp.Value)

	// Test multiple Put/Get operations
	log.Println("Testing multiple operations...")
	testData := map[string]string{
		"foo":  "bar",
		"baz":  "qux",
		"test": "value",
	}

	for k, v := range testData {
		_, err = kv.Put(context.Background(), &proto.PutRequest{
			Key:   k,
			Value: v,
		})
		if err != nil {
			log.Fatalf("Put failed for %s: %v", k, err)
		}
	}

	for k, expectedV := range testData {
		resp, err := kv.Get(context.Background(), &proto.GetRequest{
			Key: k,
		})
		if err != nil {
			log.Fatalf("Get failed for %s: %v", k, err)
		}
		if resp.Value != expectedV {
			log.Fatalf("Value mismatch for %s: expected %s, got %s", k, expectedV, resp.Value)
		}
	}
	log.Println("✓ Multiple operations succeeded")

	fmt.Println("\n=== All tests passed! ===")
}
