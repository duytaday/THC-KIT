"""Signed sandbox entitlements shared by the local editor and clients."""
import argparse
import base64
import binascii
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

from engine import media

PLANS = ('Trial', 'Creator Pro')
WEEK = 7 * 86400
PILOT = 'thc-pilot.json'
TOKEN = 'thc-activation.json'


class LicenseError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def crypt(tool, args, data=None, cwd=None):
    result = subprocess.run([str(tool), *map(str, args)], input=data, capture_output=True,
                            timeout=20, cwd=cwd, **media.launch_options())
    if result.returncode:
        raise ValueError('OpenSSL rejected the key or signature.')
    return result.stdout


def configure(root, tool, public):
    root.mkdir(parents=True, exist_ok=True)
    tool, public = tool.resolve(strict=True), public.resolve(strict=True)
    key = public.read_text(encoding='ascii')
    if not key.startswith('-----BEGIN PUBLIC KEY-----'):
        raise ValueError('Provide only the issuer public key.')
    crypt(tool, ['pkey', '-pubin', '-noout'], key.encode('ascii'))
    configuration = dict(version=1, device=uuid.uuid4().hex, challenge=uuid.uuid4().hex,
                         public_key=key, kid=hashlib.sha256(key.encode()).hexdigest(),
                         openssl=str(tool))
    with (root/PILOT).open('x', encoding='utf-8') as target:
        json.dump(configuration, target)
    return challenge(root)


def challenge(root):
    cfg = read(root/PILOT)
    return {k: cfg[k] for k in ('version', 'device', 'challenge', 'kid')}


def sign(private, tool, claim, plan, seconds):
    if plan not in PLANS or type(seconds) is not int or not 0 < seconds <= WEEK:
        raise ValueError('Sandbox duration must be positive and at most seven days.')
    if set(claim) != {'device','challenge','kid','version'} or claim['version'] != 1:
        raise ValueError('Use the challenge exported by the pilot workspace.')
    now = int(time.time())
    claims = dict(**claim, plan=plan, issued_at=now, expires_at=now+seconds,
                  issuer='thc-sandbox', feature='render', activation=uuid.uuid4().hex)
    signature = crypt(tool, ['dgst','-sha256','-sign',private], canonical(claims))
    return dict(claims=claims, signature=base64.b64encode(signature).decode())


def verified(root, config, envelope, now=None):
    if now is None:
        now = int(time.time())
    try:
        claims = envelope['claims']
        if not isinstance(claims,dict):
            raise ValueError('Invalid license claims.')
        signature = base64.b64decode(envelope['signature'],validate=True)
        with tempfile.TemporaryDirectory(prefix='.thc-license-',dir=root) as scratch:
            directory = Path(scratch)
            public, sig = directory/'public.pem', directory/'signature.bin'
            public.write_bytes(config['public_key'].encode('ascii'))
            sig.write_bytes(signature)
            crypt(config['openssl'], ['dgst','-sha256','-verify',public.name,'-signature',sig.name],
                  canonical(claims), cwd=directory)
    except (OSError, ValueError, TypeError, KeyError, binascii.Error, subprocess.SubprocessError) as error:
        raise LicenseError('LICENSE_INVALID','Chữ ký license không hợp lệ hoặc thiếu runtime xác minh.') from error
    if claims.get('kid') != config['kid'] or claims.get('version') != 1 or claims.get('issuer') != 'thc-sandbox':
        raise LicenseError('LICENSE_INVALID','License không thuộc issuer sandbox đã cấu hình.')
    if claims.get('device') != config['device'] or claims.get('challenge') != config['challenge']:
        raise LicenseError('LICENSE_DEVICE_MISMATCH','License được cấp cho một workspace khác.')
    issued, expires = claims.get('issued_at'), claims.get('expires_at')
    if (type(issued) is not int or type(expires) is not int or issued > now+60
            or not 0 < expires-issued <= WEEK or claims.get('plan') not in PLANS
            or claims.get('feature') != 'render'):
        raise LicenseError('LICENSE_INVALID','Thông tin quyền hoặc thời hạn không hợp lệ.')
    return dict(status='LICENSE_EXPIRED' if now>=expires else 'ACTIVE', plan=claims['plan'],
                expires_at=expires, mode='sandbox')


def status(root):
    if not (root/PILOT).is_file():
        return dict(status='LEGACY',mode='local')
    if not (root/TOKEN).is_file():
        return dict(status='LICENSE_REQUIRED',mode='sandbox')
    try:
        return verified(root,read(root/PILOT),read(root/TOKEN))
    except LicenseError as error:
        return dict(status=error.code,mode='sandbox')
    except (OSError, ValueError, KeyError, TypeError):
        return dict(status='LICENSE_INVALID',mode='sandbox')


def activate(root, envelope):
    if not (root/PILOT).is_file():
        raise LicenseError('LICENSE_REQUIRED','Workspace chưa được cấu hình sandbox.')
    result = verified(root, read(root/PILOT), envelope)
    if result['status'] != 'ACTIVE':
        raise LicenseError('LICENSE_EXPIRED','License đã hết hạn.')
    if (root/TOKEN).is_file() and read(root/TOKEN)==envelope:
        return {**result,'replayed':True}
    tmp=root/(TOKEN+'-'+uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_bytes(canonical(envelope))
        tmp.replace(root/TOKEN)
    finally:
        tmp.unlink(missing_ok=True)
    return result


def require(root):
    value = status(root)['status']
    if value not in ('ACTIVE','LEGACY'):
        raise LicenseError(value, 'Kích hoạt hoặc gia hạn license THC để gửi lượt dựng mới.')


def run(argv):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    for action in ('init','challenge','status','activate'):
        cmd=sub.add_parser(action)
        cmd.add_argument('--workspace', type=Path, required=True)
        if action=='init':
            cmd.add_argument('--openssl',type=Path,required=True)
            cmd.add_argument('--public-key',type=Path,required=True)
        if action=='activate':
            cmd.add_argument('--file',type=Path,required=True)
    issuer=sub.add_parser('sandbox-issue')
    issuer.add_argument('--private-key',type=Path,required=True)
    issuer.add_argument('--openssl',type=Path,required=True)
    issuer.add_argument('--challenge',type=Path,required=True)
    issuer.add_argument('--plan',choices=PLANS,required=True)
    issuer.add_argument('--seconds',type=int,default=WEEK)
    args=parser.parse_args(argv)
    try:
        if args.action=='sandbox-issue':
            value=sign(args.private_key,args.openssl,read(args.challenge),args.plan,args.seconds)
        else:
            root=args.workspace.resolve()
            if args.action=='init':
                value=configure(root,args.openssl,args.public_key)
            elif args.action=='activate':
                value=activate(root,read(args.file))
            else:
                value=globals()[args.action](root)
        print(json.dumps(value,ensure_ascii=False))
        return 0
    except LicenseError as error:
        print(json.dumps(dict(code=error.code,error=str(error)),ensure_ascii=False))
        return 3
