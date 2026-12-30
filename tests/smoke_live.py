"""Perform one genuine stdio MCP request against the user's local server."""
import json
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
requests = [
    {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 'smoke', 'version': '0.1'}}},
    {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
    {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'localcrew_status', 'arguments': {}}},
    {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'delegate', 'arguments': {'task': 'Write a Python function add(a,b) returning their sum. Return only the function.', 'max_tokens': 128}}},
]
proc = subprocess.run([sys.executable, str(root / 'server.py')], input='\n'.join(map(json.dumps, requests))+'\n', capture_output=True, encoding='utf-8', timeout=120, check=True)
replies = [json.loads(line) for line in proc.stdout.splitlines()]
assert [r['id'] for r in replies] == [1, 2, 3, 4]
for r in replies[2:]:
    assert not r['result'].get('isError'), r
    print(r['result']['content'][0]['text'])
