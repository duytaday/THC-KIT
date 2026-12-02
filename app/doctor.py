"""Report local Cutroom prerequisites without opening or changing a project."""

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

import asr_setup
from version import VERSION
from workspace import configure_tools


def check_workspace(root):
    if not root.is_dir():
        return dict(status='BLOCKED', detail='Create or choose the intended workspace directory.')
    try:
        with tempfile.TemporaryDirectory(prefix='.thc-doctor-', dir=root) as temporary:
            probe = Path(temporary) / 'probe'
            probe.write_bytes(b'THC')
            if probe.read_bytes() != b'THC':
                raise OSError('Workspace read-back failed.')
    except OSError as error:
        return dict(status='BLOCKED', detail=str(error))
    return dict(status='PASS', read=True, write=True)


def check_executable(name):
    path = shutil.which(name)
    if not path:
        return dict(status='BLOCKED', detail=f'Put {name} on PATH or in the kit bin directory.')
    try:
        process = subprocess.run([path, '-version'], capture_output=True, text=True,
                                 encoding='utf-8', errors='replace', timeout=10)
    except (OSError, subprocess.SubprocessError) as error:
        return dict(status='BLOCKED', path=path, detail=str(error))
    lines = process.stdout.splitlines()
    if process.returncode or not lines:
        return dict(status='BLOCKED', path=path, detail='Executable did not return its version.')
    return dict(status='PASS', path=path, version=lines[0])


def inspect(root):
    workspace = check_workspace(root)
    available = configure_tools(root)
    explicit_bin = os.environ.get('CUTROOM_FFMPEG_BIN')
    if explicit_bin and not available:
        renderer = {name: dict(status='BLOCKED', detail='Check CUTROOM_FFMPEG_BIN: the directory needs both tools.')
                    for name in ('ffmpeg', 'ffprobe')}
    else:
        renderer = {name: check_executable(name) for name in ('ffmpeg', 'ffprobe')}
    asr = dict(status='NOT_CHECKED', detail='Leave the workspace inaccessible until its path is fixed.')
    if workspace['status'] == 'PASS':
        try:
            asr = asr_setup.Setup(root).snapshot()
        except (OSError, ValueError, KeyError, TypeError) as error:
            asr = dict(status='NEEDS_SETUP', detail=str(error))
    import entitlements
    checks = dict(workspace=workspace, renderer=renderer, asr=asr,
                  license=entitlements.status(root),
                  mcp=dict(status='AVAILABLE', codex_cli_on_path=shutil.which('codex') is not None))
    local_ready = workspace['status']=='PASS' and all(tool['status']=='PASS' for tool in renderer.values())
    return dict(version=VERSION, os=platform.system(), arch=platform.machine(), python=sys.version.split()[0],
                workspace=str(root), local_edit_with_timed_script=local_ready, mvp_acceptance='NOT_RUN', checks=checks)


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True, help='An existing local workspace directory')
    parser.add_argument('--json', action='store_true', help='Print machine-readable diagnostics')
    args = parser.parse_args(argv)
    result = inspect(args.workspace.expanduser().resolve())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('THC', result['version'], '·', result['workspace'])
        for name, value in result['checks'].items():
            if name == 'renderer':
                for tool, report in value.items():
                    print(name+'/'+tool, report['status'], report.get('detail') or report.get('version',''))
            else:
                print(name, value['status'], value.get('detail') or value.get('stage',''))
    return 0 if result['local_edit_with_timed_script'] else 2
