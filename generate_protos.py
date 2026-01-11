#!/usr/bin/env python3
"""
Script to generate Python protobuf and gRPC code from .proto files.
"""

import subprocess
import sys
from pathlib import Path


def generate_protos():
    """Generate Python code from proto files."""
    proto_dir = Path("go_plugin_py/proto")
    proto_files = list(proto_dir.glob("*.proto"))

    if not proto_files:
        print("No .proto files found in go_plugin_py/proto/")
        return 1

    print(f"Found {len(proto_files)} proto files")

    for proto_file in proto_files:
        print(f"Generating Python code for {proto_file.name}...")

        cmd = [
            sys.executable,
            "-m",
            "grpc_tools.protoc",
            f"--proto_path={proto_dir}",
            f"--python_out={proto_dir}",
            f"--grpc_python_out={proto_dir}",
            f"--pyi_out={proto_dir}",
            str(proto_file),
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            print(f"Error generating code for {proto_file.name}:")
            print(result.stderr)
            return 1

        print(f"✓ Generated code for {proto_file.name}")

    print("\n✓ All proto files generated successfully!")
    return 0


if __name__ == "__main__":
    sys.exit(generate_protos())
