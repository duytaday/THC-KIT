"""Render the bank episode from the audited study, editable plates and matched V11 close."""
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from .reference_review import read, sha
from . import v11_review as review

def render(plan):
    plan = Path(plan).resolve()
    job = read(plan)
    assets = review.sources(job)
    target = plan.parent / 'edit.mp4'
    if target.exists():
        raise ValueError('Use a fresh revision directory for a new render')
    # The base uses the original dialogue and the measured cue peaks at frames 1207/1247.
    with tempfile.TemporaryDirectory(dir=plan.parent) as tmp:
        work = Path(tmp)
        credit = Image.new('RGBA', (720,46))
        draw = ImageDraw.Draw(credit)
        font = ImageFont.truetype(str(Path(__file__).resolve().parents[1]/'navy_assets/Inter-Medium.ttf'),17)
        draw.rounded_rectangle((41,3,543,40), radius=4, fill=(5,23,40,226))
        draw.text((50,10),'Quầy đổi tiền · Zagreb   |   © European Union, 2022',font=font,fill='white')
        credit.save(work/'credit.png')
        command = ['ffmpeg','-nostdin','-v','error','-n']
        for key in ('base','presenter','spread','expenses','office','reference'):
            command.extend(['-i',str(assets[key])])
        command += ['-i',str(work/'credit.png')]
        # Every trim is in episode frames at 30 fps. Foreground-only layers keep the common hook and captions.
        filters = [
            '[0:v]fps=30,settb=1/30,setpts=N,split=2[full][demo]',
            '[demo]crop=720:478:0:184,scale=602:400,pad=720:680:46:0:color=0x081e34[upper]',
            "[full][upper]overlay=0:184:enable='between(n,143,320)+between(n,1395,1560)'[b]",
            '[1:v]fps=30,split=4[p1][p2][flowface][resultface]',
            '[flowface]trim=start_frame=143:end_frame=321,crop=720:820:0:154,scale=244:278,settb=1/30,setpts=N+143[flow]', 
            '[resultface]trim=start_frame=1395:end_frame=1561,crop=720:820:0:154,scale=244:278,settb=1/30,setpts=N+1395[result]',
            '[b][flow]overlay=180:584:eof_action=pass:repeatlast=0[bf]',
            '[bf][result]overlay=180:584:eof_action=pass:repeatlast=0[br]',
            '[5:v]fps=30,split=2[opening][ending]',
            '[opening]trim=end_frame=143,settb=1/30,setpts=N[intro]',
            '[br][intro]overlay=eof_action=pass:repeatlast=0[b1]',
            '[2:v]scale=572:348,pad=720:672:46:0:color=0x081e34,settb=1/30,setpts=N+392[chart]',
            '[b1][chart]overlay=0:184:eof_action=pass:repeatlast=0[b2]',
            '[p1]trim=start_frame=392:end_frame=647,crop=720:776:0:176,scale=306:330,settb=1/30,setpts=N+392[face]',
            '[b2][face]overlay=148:532:eof_action=pass:repeatlast=0[b3]',
            '[3:v]settb=1/30,setpts=N+775[cost]',
            '[b3][cost]overlay=0:184:eof_action=pass:repeatlast=0[b4]',
            '[p2]trim=start_frame=775:end_frame=941,crop=720:820:0:154,scale=192:218,pad=244:218:26:0:color=0x081e34,settb=1/30,setpts=N+775[face2]',
            '[b4][face2]overlay=182:622:eof_action=pass:repeatlast=0[b5]',
            '[4:v]fps=30,split=2[office][rates]',
            '[office]trim=start_frame=115:end_frame=155,setpts=PTS-STARTPTS[buy]',
            '[rates]trim=start_frame=216:end_frame=267,setpts=PTS-STARTPTS[sell]',
            '[buy][sell]concat=n=2:v=1:a=0,scale=720:405,crop=720:264:0:60,setsar=1,settb=1/30,setpts=N+1207[fx]',
            '[b5][fx]overlay=0:184:eof_action=pass:repeatlast=0[b6]',
            "[b6][6:v]overlay=0:397:enable='between(n,1207,1297)'[b7]",
            '[ending]trim=start_frame=1561:end_frame=1889,settb=1/30,setpts=N+1561[close]',
            '[b7][close]overlay=0:0:eof_action=pass:repeatlast=0[v]',
            '[5:a]aresample=48000,atrim=end_sample=232000,asetpts=PTS-STARTPTS[opening_audio]',
            '[5:a]aresample=48000,atrim=start_sample=2494400:end_sample=3022400,asetpts=PTS-STARTPTS[a2]',
            '[0:a]aresample=48000,atrim=start_sample=228800:end_sample=2497600,asetpts=PTS-STARTPTS[body_audio]',
            '[opening_audio][body_audio]acrossfade=ns=3200:c1=tri:c2=tri[a1]',
            '[a1][a2]acrossfade=ns=3200:c1=tri:c2=tri[a]'
        ]
        # Audio overlaps keep the opening, dialogue and closing shots on the original clock.
        staged=work/'render.mp4'
        subprocess.run(command+['-filter_complex',';'.join(filters),'-map','[v]','-map','[a]','-map_metadata','-1','-metadata','comment=THC reference-review '+review.PROFILE,'-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart',str(staged)],check=True)
        staged.rename(target)
    return target


