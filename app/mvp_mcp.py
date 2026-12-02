"""THC local MCP stdio server. Tool arguments are IDs, never file paths."""
import argparse
import json
from pathlib import Path
import sys
import urllib.error

from mvp_service import ID
from version import VERSION
from workspace_session import exchange


def schema(props, optional=None):
    return {'type':'object','properties':{**props, **(optional or {})},
            'required':list(props),'additionalProperties':False}


SCENE_FIELDS = {**{name: {'type':'string'} for name in ('recording','export','sha256')},
                'frame': {'type':'integer'},
                'decision': schema({'action': {'type':'string','enum':['caption','broll','presenter','region_emphasis']}},
                                   {'cue': {'type':'integer'}, 'text': {'type':'string'}, 'asset': {'type':'string'}})}
SCENE_OPTIONAL = {name: {'type':'string'} for name in ('annotation', 'style_instruction')}


TOOL_DEFS={
    'thc_scene_preview_v1': ('Preview a typed patch on an exact exported frame and return preview_sha256. A region edit requires a saved Outputs annotation ID.',
                             schema(SCENE_FIELDS, SCENE_OPTIONAL), 'scene-preview'),
    'thc_scene_apply_v1': ('Apply one typed scene patch and retain the prior export. Pass preview_sha256 with the exact patch shown before confirmation. Retry with the same request_id.',
                           schema({**SCENE_FIELDS, 'request_id': {'type':'string'}},
                                  {**SCENE_OPTIONAL, 'preview_sha256': {'type':'string', 'pattern':'^[0-9a-f]{64}$'}}), 'scene-apply'),
    'thc_preflight': ('Read the license and current revision of an operator-pinned recording.',
                      schema({'recording':{'type':'string'}}), 'describe'),
    'thc_submit_draft': ('Queue a local draft from the approved recording and its attached script. Keep the same request_id for retries.',
                         schema({'recording':{'type':'string'},'revision':{'type':'integer'},
                                 'profile':{'type':'string','enum':['9:16','16:9','both']},
                                 'request_id':{'type':'string'}}), 'submit'),
    'thc_job_status': ('Read job status and exact export IDs in the pinned recording scope.',
                       schema({'recording':{'type':'string'},'job':{'type':'string'}}), 'status'),
    'thc_edit_caption': ('Replace the selected exported caption. Bind to the exact export and frame, and retry with the same request_id.',
                         schema({'recording':{'type':'string'},'export':{'type':'string'},'sha256':{'type':'string'},
                                 'frame':{'type':'integer'},'text':{'type':'string'},'request_id':{'type':'string'}}), 'edit'),
}


def invoke(root, allowed, name, args):
    if name not in TOOL_DEFS:
        raise ValueError('Unknown THC tool.')
    _, contract, action=TOOL_DEFS[name]
    if not isinstance(args,dict) or not set(contract['required']) <= args.keys() or args.keys() - contract['properties'].keys():
        raise ValueError('Tool arguments differ from the declared schema.')
    if not isinstance(args['recording'],str) or args['recording'] not in allowed:
        raise PermissionError('Recording is outside the operator-pinned scope.')
    return exchange(root,'/api/mvp',dict(action=action,request=args))


def stdio(root, allowed):
    supported={'2024-11-05','2025-03-26','2025-06-18','2025-11-25'}
    for line in sys.stdin:
        request_id=None
        try:
            msg=json.loads(line)
            if not isinstance(msg,dict) or msg.get('jsonrpc')!='2.0':
                raise ValueError('Invalid JSON-RPC request.')
            if 'id' not in msg:
                continue
            request_id=msg['id']
            method=msg.get('method')
            params=msg.get('params',{})
            if method=='initialize':
                protocol=params.get('protocolVersion')
                result=dict(protocolVersion=protocol if protocol in supported else '2025-06-18',
                    capabilities={'tools':{}},serverInfo={'name':'thc','version':VERSION})
            elif method=='tools/list':
                result={'tools':[dict(name=name,description=d,inputSchema=s,
                    annotations={'readOnlyHint':a in ('status','describe','scene-preview'),'openWorldHint':False})
                    for name,(d,s,a) in TOOL_DEFS.items()]}
            elif method=='ping':
                result={}
            elif method=='tools/call':
                try:
                    payload=invoke(root, allowed, params['name'],params.get('arguments',{}))
                    failed=False
                except urllib.error.HTTPError as error:
                    body=json.loads(error.read(32768))
                    payload=dict(error=body.get('error','Local service rejected the request.'),
                                 code=body.get('code',f'HTTP_{error.code}'))
                    failed=True
                except (OSError, ValueError, KeyError, TypeError) as error:
                    payload=dict(error='Local Cutroom service is unavailable or the tool arguments are invalid.',
                                 code='LOCAL_SERVICE_UNAVAILABLE' if isinstance(error,OSError) and not isinstance(error,PermissionError)
                                 else 'SCOPE_DENIED' if isinstance(error,PermissionError) else 'INVALID_ARGUMENT')
                    failed=True
                result=dict(content=[dict(type='text',text=json.dumps(payload,ensure_ascii=False))],
                            structuredContent=payload,isError=failed)
            else:
                reply=dict(jsonrpc='2.0',id=request_id,error={'code':-32601,'message':'Method not found'})
                print(json.dumps(reply),flush=True)
                continue
            reply=dict(jsonrpc='2.0',id=request_id,result=result)
        except (ValueError, TypeError, KeyError, AttributeError):
            reply=dict(jsonrpc='2.0',id=request_id,error={'code':-32600,'message':'Invalid request'})
        print(json.dumps(reply,ensure_ascii=False),flush=True)


def run(argv):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['serve'])
    parser.add_argument('--workspace',required=True,type=Path)
    parser.add_argument('--recording',action='append',required=True)
    args=parser.parse_args(argv)
    if not all(ID.fullmatch(r) for r in args.recording):
        parser.error('Use exact recording IDs from the local workspace.')
    stdio(args.workspace.resolve(strict=True),set(args.recording))
    return 0
