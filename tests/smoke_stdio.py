"""Offline installation smoke test: real stdio process, no model or network calls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    # Do not inherit a user's file-access scope, endpoint or Python import paths.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(('LOCALCREW_', 'PYTHON'))}
    env['LOCALCREW_BASE_URL'] = 'http://127.0.0.1:1/v1'
    requests = [
        {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
         'params': {'protocolVersion': '2025-11-25', 'capabilities': {},
                    'clientInfo': {'name': 'offline-smoke', 'version': '1'}}},
        {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
        {'jsonrpc': '2.0', 'id': 2, 'method': 'ping'},
        {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/list'},
        {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
         'params': {'name': 'propose_edit', 'arguments': {
             'file': 'server.py', 'task': 'No file access is permitted.'}}},
        {'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call',
         'params': {'name': 'unlisted_tool', 'arguments': {}}},
    ]
    # Launch from a different working directory, as in a global MCP registration.
    with tempfile.TemporaryDirectory() as cwd:
        result = subprocess.run([sys.executable, '-I', '-B', str(root / 'server.py')],
                                cwd=cwd, env=env, input='\n'.join(map(json.dumps, requests))+'\n',
                                capture_output=True, encoding='utf-8', timeout=20, check=True)
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    def require(condition, message):
        if not condition:
            raise RuntimeError(message)
    require([r['id'] for r in replies] == [1, 2, 3, 4, 5], 'Unexpected response IDs or notification reply')
    require(all(r['jsonrpc'] == '2.0' for r in replies), 'Invalid JSON-RPC version')
    handshake = replies[0]['result']
    require(handshake['protocolVersion'] == '2025-11-25' and handshake['serverInfo']['name'] == 'localcrew', 'Unexpected handshake')
    require(replies[1]['result'] == {}, 'Unexpected ping response')
    tools = replies[2]['result']['tools']
    names = [t['name'] for t in tools]
    require(len(names) == len(set(names)) == 11 and 'delegate' in names and 'stage_package' in names and 'apply' not in names, 'Unexpected tool inventory')
    require(all(t['inputSchema']['type'] == 'object' for t in tools), 'Invalid tool schema')
    for position, expected in ((3, 'LOCALCREW_ROOT'), (4, 'Unknown tool')):
        response = replies[position]['result']
        require(response.get('isError') is True and expected in response['content'][0]['text'], 'Fail-closed check failed')
    print(json.dumps({'status': 'pass', 'protocol': handshake['protocolVersion'],
                      'server_version': handshake['serverInfo']['version'],
                      'tools': len(names), 'network_calls': 0,
                      'file_access_disabled': True, 'alternate_working_directory': True}))


if __name__ == '__main__':
    main()
