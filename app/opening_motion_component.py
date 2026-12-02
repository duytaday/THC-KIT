"""Frame-driven, data-only opening compositions for Cutroom's native ASS renderer."""

from math import floor, sin, pi

from motion_render import rectangle, escaped

VERSION = 1
STYLES = {
    "A": {"name": "Typography-led", "design": "emphasis-and-rule"},
    "B": {"name": "Diagram-led", "design": "time-path"},
    "C": {"name": "Presenter-integrated", "design": "presenter-side-trace"},
}
TOKENS = {
    "font": "DejaVu Sans", "navy": "#101F38", "white": "#F8FAFC", "cyan": "#53DFFF",
    "muted": "#9DBAD8", "purple": "#BA9CFF", "easing": "cubic-out and smoothstep",
    "signature": "short cyan rule", "phases_seconds": [0, .30, .80, 1.50, 2.60, 3.0],
    "audio": "preserve_current_mix_no_new_cues",
}


def stamp(seconds):
    ticks = floor(seconds * 100)
    return f"{ticks//360000}:{ticks//6000%60:02}:{ticks//100%60:02}.{ticks%100:02}"


def clamp(value):
    return min(1, max(0, value))


def ease(value):
    return 1-(1-clamp(value))**3


def smooth(value):
    p = clamp(value)
    return p*p*(3-2*p)


def color(key):
    v = TOKENS[key]
    return v[5:7]+v[3:5]+v[1:3]


def render(episode, kind, fps, frames):
    lane = episode["layout"]["lane"]
    x, y, w, h = [round(unit * scale) for unit, scale in zip(lane, (1080,1920,1080,1920))]
    sx, sy = w/930, h/330
    font_scale = min(sx, sy)
    labels = episode["content"]
    emphasis = labels["emphasis_start"]
    contrast = labels["contrast_start"]
    events = []
    start = end = ""

    def form(level, px, py, style, body):
        events.append(f"Dialogue: {level},{start},{end},Opening,,0,0,0,,{{\\an7\\pos({px:.2f},{py:.2f}){style}}}{body}")

    def box(level, px, py, width, height, tint, opacity, radius=8, outline=False):
        alpha = round(255*(1-clamp(opacity)))
        if width < .1 or height < .1 or alpha == 255:
            return
        tags = (f"\\1a&HFF&\\3a&H{alpha:02X}&\\3c&H{color(tint)}&\\bord2"
                if outline else f"\\1a&H{alpha:02X}&\\1c&H{color(tint)}&\\bord0")
        form(level, x+px*sx, y+py*sy, "\\p1"+tags, rectangle(width*sx,height*sy,radius))

    def text(px, py, value, size, tint, opacity):
        alpha = round(255*(1-clamp(opacity)))
        if alpha < 255:
            form(4,x+px*sx,y+py*sy,
                 f"\\fs{size*font_scale:.2f}\\1c&H{color(tint)}&\\1a&H{alpha:02X}&\\q2",
                 escaped(value))

    for frame in range(frames):
        t = frame/fps
        start, end = stamp(t), stamp((frame+1)/fps)
        fade = 1-smooth((t-2.66)/.34)
        lift = 15*(1-fade)
        intro = ease(t/.31)
        amount = ease((t-emphasis)/.24)
        follow = ease((t-contrast)/.23)
        if kind == "A":
            box(0,0,26+lift,930,246,"navy",fade*.94,24)
            box(2,37,58+lift,5,52+23*intro,"cyan",fade)
            text(67,57+lift,labels["headline"],min(69,1060/len(labels["headline"])),
                 "white",fade*(.75+.25*intro))
            box(2,69,137+lift,40+260*amount,4,"cyan",fade)
            text(67,163+lift,labels["contrast"],min(61,650/len(labels["contrast"])),
                 "purple",fade*follow)
        elif kind == "B":
            box(0,0,30+lift,930,247,"navy",fade*.92,24)
            text(34,60+lift,labels["context"],min(54,770/len(labels["context"])),"white",fade)
            text(34,157+lift,labels["emphasis"],min(61,715/len(labels["emphasis"])),
                 "cyan",fade*amount)
            box(1,370,194+lift,506,4,"muted",fade*.45)
            path = (min(.78,.06+.28*intro+.44*amount)+.22*follow)
            box(2,370,194+lift,506*path,4,"cyan",fade)
            box(3,362+506*path,187+lift,16,16,"cyan",fade,.8)
            for tick in range(6):
                progress = tick/5
                box(3,365+506*progress,186+lift,9,20,
                    "cyan" if progress<=path else "muted",fade*(.8 if progress<=path else .5))
            end_radius = 6+10*follow
            box(3,875-end_radius,196+lift-end_radius,2*end_radius,2*end_radius,
                "purple",fade*follow,16,True)
            text(572,223+lift,labels["contrast"],min(49,428/len(labels["contrast"])),"purple",fade*follow)
        else:
            # Trace runs around the measured presenter boundary. Every pose stays outside it.
            side = episode["layout"]["presenter_side"]
            rail_x = round(side[0]*1080)
            rail_y = round(side[1]*1920)
            rail_h = round(side[3]*1920)
            rail_alpha = round(255*(1-fade))
            rise = .38+.62*ease(t/.64)
            form(1,rail_x,rail_y+rail_h*(1-rise),
                 f"\\p1\\1c&H{color('cyan')}&\\1a&H{rail_alpha:02X}&\\bord0",
                 rectangle(max(3,round(side[2]*1080)),rail_h*rise,3))
            box(0,4,28+lift,922,231,"navy",fade*.95,24)
            box(2,36,47+lift,85+138*intro,5,"cyan",fade)
            text(37,75+lift,labels["context"],min(58,770/len(labels["context"])),"white",fade)
            width = 104+226*amount
            box(1,37,145+lift,width,72,"navy",fade,13)
            box(2,37,145+lift,width,72,"cyan",fade*(.72+.25*amount),13,True)
            text(53,152+lift,labels["emphasis"],min(47,577/len(labels["emphasis"])),"cyan",fade*amount)
            text(516,157+lift,labels["contrast"],min(47,471/len(labels["contrast"])),"purple",fade*follow)
    header = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\n"
              "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
              "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
              "Alignment, MarginL, MarginR, MarginV, Encoding\n"
              f"Style: Opening,{TOKENS['font']},48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1\n"
              "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    return header+"\n".join(events)+"\n"
