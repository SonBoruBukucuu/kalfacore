"""Independent synthetic API migration cases. Candidate Python is never executed."""
import ast
import json

FIELDS = ["code"]
RULES = (
    "Each record contains a JSON-encoded Python module in its source field. "
    "For each module rename ONLY the timeout parameter of the local top-level fetch function to timeout_s, "
    "rename its corresponding references inside fetch, change its default from 5 to 15, "
    "and rename timeout= keywords on calls to that local fetch function to timeout_s=. "
    "Keep all other values, functions, names, strings, keyword arguments, imports and behavior unchanged. "
    "Return each record ID with exactly one field code containing the entire updated Python source as a JSON string. "
    "Do not add commentary, new functions, or Markdown fences inside code."
)

# Explicit before/after pairs: different signatures, branches and call sites.
# Each pair is independent; no generated answer or runtime is used as oracle.
PAIRS = [
    ("def fetch(url, timeout=5):\n    return (url, timeout)\nresult = fetch('a', timeout=7)\n",
     "def fetch(url, timeout_s=15):\n    return (url, timeout_s)\nresult = fetch('a', timeout_s=7)\n"),
    ("def fetch(url, *, timeout=5):\n    return url, timeout * 2\nresult = fetch('b')\n",
     "def fetch(url, *, timeout_s=15):\n    return url, timeout_s * 2\nresult = fetch('b')\n"),
    ("def fetch(url, timeout=5):\n    if timeout < 0:\n        raise ValueError('timeout')\n    return url, timeout\nvalue = fetch('c', 3)\n",
     "def fetch(url, timeout_s=15):\n    if timeout_s < 0:\n        raise ValueError('timeout')\n    return url, timeout_s\nvalue = fetch('c', 3)\n"),
    ("def other(timeout=9):\n    return timeout\ndef fetch(url, timeout=5):\n    return other(timeout=timeout)\nresult = fetch('d', timeout=8)\n",
     "def other(timeout=9):\n    return timeout\ndef fetch(url, timeout_s=15):\n    return other(timeout=timeout_s)\nresult = fetch('d', timeout_s=8)\n"),
    ("timeout = 99\ndef fetch(url, timeout=5):\n    return {'timeout': timeout}\nresult = fetch('e')\n",
     "timeout = 99\ndef fetch(url, timeout_s=15):\n    return {'timeout': timeout_s}\nresult = fetch('e')\n"),
    ("def fetch(url: str, timeout: int = 5) -> tuple:\n    return (url, timeout)\nresult = fetch(url='f', timeout=6)\n",
     "def fetch(url: str, timeout_s: int = 15) -> tuple:\n    return (url, timeout_s)\nresult = fetch(url='f', timeout_s=6)\n"),
    ("def fetch(url, timeout=5, retries=2):\n    return [timeout for _ in range(retries)]\nresult = fetch('g', retries=3, timeout=4)\n",
     "def fetch(url, timeout_s=15, retries=2):\n    return [timeout_s for _ in range(retries)]\nresult = fetch('g', retries=3, timeout_s=4)\n"),
    ("def fetch(url, timeout=5):\n    return f'{url}:{timeout}'\ndef main(timeout):\n    return fetch('h', timeout=timeout)\n",
     "def fetch(url, timeout_s=15):\n    return f'{url}:{timeout_s}'\ndef main(timeout):\n    return fetch('h', timeout_s=timeout)\n"),
    ("def fetch(url, timeout=5):\n    return timeout or 1\nvalues = [fetch('i', timeout=n) for n in range(3)]\n",
     "def fetch(url, timeout_s=15):\n    return timeout_s or 1\nvalues = [fetch('i', timeout_s=n) for n in range(3)]\n"),
    ("def fetch(url, timeout=5):\n    timeout += 1\n    return timeout\nresult = fetch('j', timeout=9)\n",
     "def fetch(url, timeout_s=15):\n    timeout_s += 1\n    return timeout_s\nresult = fetch('j', timeout_s=9)\n"),
    ("def fetch(url, timeout=5):\n    return (lambda: timeout)()\nresult = fetch('k', timeout=2)\n",
     "def fetch(url, timeout_s=15):\n    return (lambda: timeout_s)()\nresult = fetch('k', timeout_s=2)\n"),
    ("import math\ndef fetch(url, timeout=5):\n    return math.ceil(timeout / 2)\ntext = 'fetch(timeout=5)'\nresult = fetch('l', timeout=11)\n",
     "import math\ndef fetch(url, timeout_s=15):\n    return math.ceil(timeout_s / 2)\ntext = 'fetch(timeout=5)'\nresult = fetch('l', timeout_s=11)\n"),
]

RECORDS = {f"EDIT-{i:02}": pair for i, pair in enumerate(PAIRS, 1)}


def input_lines():
    return [f"{key}: {json.dumps({'source': pair[0]})}" for key, pair in RECORDS.items()]


def matches(value):
    if not isinstance(value, dict) or set(value) != set(RECORDS):
        return False
    try:
        for key, (_, expected) in RECORDS.items():
            row = value[key]
            if not isinstance(row, dict) or set(row) != {"code"} or not isinstance(row["code"], str):
                return False
            if ast.dump(ast.parse(row["code"])) != ast.dump(ast.parse(expected)):
                return False
        return True
    except (SyntaxError, ValueError, TypeError, RecursionError):
        return False
