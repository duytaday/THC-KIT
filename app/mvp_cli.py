"""CLI for the same pinned-workspace pilot operations used by MCP."""
import argparse
import json
from pathlib import Path
import urllib.error
from workspace_session import exchange

def run(argv):
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='action',required=True)
    for action in ('describe','submit','status','edit','scene-preview','scene-apply'):
        cmd=commands.add_parser(action)
        cmd.add_argument('--workspace',required=True,type=Path)
        cmd.add_argument('--recording',required=True)
        if action in ('scene-preview', 'scene-apply'):
            cmd.add_argument('--command', required=True, type=Path)
        if action in ('submit','edit'):
            cmd.add_argument('--request-id',required=True)
        if action=='submit':
            cmd.add_argument('--revision',required=True,type=int)
            cmd.add_argument('--profile',required=True,choices=['9:16','16:9','both'])
        if action=='status':
            cmd.add_argument('--job',required=True)
        if action=='edit':
            cmd.add_argument('--export',required=True)
            cmd.add_argument('--sha256',required=True)
            cmd.add_argument('--frame',required=True,type=int)
            cmd.add_argument('--text',required=True)
    args=vars(parser.parse_args(argv))
    root=args.pop('workspace')
    action=args.pop('action')
    try:
        if action in ('scene-preview', 'scene-apply'):
            command=json.loads(args['command'].read_text(encoding='utf-8-sig'))
            if not isinstance(command,dict) or command.get('recording',args['recording'])!=args['recording']:
                raise ValueError('Scene command does not match --recording.')
            args={**command,'recording':args['recording']}
        data=exchange(root,'/api/mvp',dict(action=action,request=args))
    except urllib.error.HTTPError as error:
        print(error.read().decode('utf-8'))
        return 3
    except (OSError,ValueError) as error:
        print(json.dumps(dict(code='LOCAL_SERVICE_UNAVAILABLE',error=str(error)),ensure_ascii=False))
        return 3
    print(json.dumps(data,ensure_ascii=False))
    return 0
