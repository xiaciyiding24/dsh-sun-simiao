#!/usr/bin/env python3
"""Environment probe for dsh-sun-simiao (DSH plugin build, Python 3.9+ stdlib only).

Checks the Python runtime, required skill scripts, workspace output root and
writability, then prints a JSON report with a degradation hint. No network,
no third-party packages, no credentials.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

PLUGIN = "dsh-sun-simiao"
OUTPUT_DIRNAME = "孙思邈问诊"
REQUIRED = [
  "scripts/mcp_server.py",
  "scripts/consult_record.py",
  "scripts/kb_sync.py"
]
SKILL_ROOT = Path(__file__).resolve().parent.parent

def check_output(out):
    """Try to create the output root and write/remove one temp file."""
    try:
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix='.dsh-probe-', dir=str(out), delete=True) as fh:
            fh.write(b'ok')
        return True, None
    except OSError as exc:
        return False, str(exc)

def probe():
    workspace = Path(os.environ.get("DSH_WORKSPACE") or os.getcwd()).resolve()
    out = workspace / OUTPUT_DIRNAME
    scripts = [
        {'path': rel, 'present': (SKILL_ROOT / rel).is_file()}
        for rel in REQUIRED
    ]
    missing = [item['path'] for item in scripts if not item['present']]
    writable, error = check_output(out)
    python_ok = sys.version_info >= (3, 9)
    local_scripts = python_ok and not missing and writable
    if local_scripts:
        degradation = 'full: local scripts available, use them for deterministic checks'
    elif not python_ok:
        degradation = 'text-only: Python 3.9+ missing, reason from the model and templates only'
    elif missing:
        degradation = 'text-only: required scripts missing (' + ', '.join(missing) + '), declare the gap'
    else:
        degradation = 'text-only: output root not writable, return results in-chat and say why no files were written'
    return {
        'plugin': PLUGIN,
        'skillRoot': str(SKILL_ROOT),
        'workspace': str(workspace),
        'outputRoot': str(out),
        'python': sys.version.split()[0],
        'pythonOk': python_ok,
        'requiredScripts': scripts,
        'missingScripts': missing,
        'outputWritable': writable,
        'outputError': error,
        'capabilities': {
            'localScripts': local_scripts,
            'textFallback': True,
            'webData': 'via harness tools (read_page / web_search), never from this script',
        },
        'degradation': degradation,
        'ok': local_scripts,
    }

if __name__ == "__main__":
    print(json.dumps(probe(), ensure_ascii=False, indent=2))
