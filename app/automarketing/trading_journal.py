"""Original close-up of the example ledger. All amounts are in millions of VND."""
from functools import lru_cache
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

from .reference_review import sha

FONTS = Path(__file__).resolve().parents[1] / 'navy_assets'
SIZE = (606, 680)


@lru_cache(maxsize=32)
def font(size, bold):
    return ImageFont.truetype(str(FONTS / ('Inter-ExtraBold.ttf' if bold else 'Inter-Medium.ttf')), size)


def frame(data, index):
    page = Image.new('RGB', SIZE, '#eeeade')
    pen = ImageDraw.Draw(page)
    ink, muted = '#172e37', '#4e6064'
    green, red = '#006651', '#993e2d'
    wins, gain, losses, loss = (data[k] for k in ('wins','gain','losses','loss'))
    if any(type(v) is not int or v <= 0 for v in (wins,gain,losses,loss)):
        raise ValueError('Expected positive whole trade counts and amounts')
    plus, minus = wins * gain, losses * loss
    def label(x, y, value, size, color=ink, bold=False):
        pen.text((x,y), value, font=font(size,bold), fill=color, anchor='lt')

    pen.rectangle((0,0,606,12), fill='#16846d')
    label(30,36,'QUANTECHCAP   /   SỔ LỆNH',21,muted,True)
    label(28,83,'Nhật ký giao dịch',49,ink,True)
    label(30,153,f'{wins+losses} lệnh đã đóng  ·  Đơn vị: triệu đồng',24,muted)
    pen.line((29,202,577,202),fill='#9dadaa',width=2)
    for x, heading, count, amount, total, color, tint, sign in (
        (22,'Tiền thắng',wins,gain,plus,green,'#d8e9de','+'),
        (307,'Tiền thua',losses,loss,minus,red,'#f0dfd4','−')):
        pen.rounded_rectangle((x,229,x+275,457),radius=12,fill=tint)
        label(x+14,254,heading,36,color,True)
        label(x+14,321,f'{count} lệnh × {amount} triệu',26,ink)
        label(x+14,382,f'{sign}{total} triệu',40,color,True)
    pen.rounded_rectangle((22,487,582,644),radius=14,fill=ink)
    label(43,510,'KẾT QUẢ SAU 10 LỆNH' if wins+losses==10 else 'KẾT QUẢ SAU KHI ĐÓNG LỆNH',20,'#bfd6d1',True)
    net=str(plus-minus).replace('-','−')
    label(41,565,f'{plus} − {minus} = {net} triệu',44,'#ffffff',True)
    # The amounts are legible from frame one. The underline reaches the debit
    # column first, then the result while the speaker finishes the sentence.
    for start, x, y, width, color in ((0,322,439,221,red),(24,43,626,306,'#8cddbd')):
        progress = min(1,max(0,(index-start)/13))
        if progress:
            pen.line((x,y,x+round(width*progress),y),fill=color,width=4)
    return page


def build(spec, dest, name):
    a,b = spec['start'],spec['end']
    temp = dest.with_suffix('.building.mp4')
    from shutil import which
    cmd = [which('ffmpeg') or 'ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pixel_format','rgb24',
           '-video_size','606x680','-framerate','30','-i','pipe:0','-an','-c:v','libx264',
           '-preset','veryfast','-crf','16','-pix_fmt','yuv420p',str(temp)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        try:
            for i in range(b-a):
                proc.stdin.write(frame(spec['example'],i).tobytes())
        finally:
            proc.stdin.close()
        if proc.wait():
            raise RuntimeError('Ledger render failed')
    temp.replace(dest)
    return dict(spec,kind='broll',name=name,offset=0,path=str(dest),sha256=sha(dest))
