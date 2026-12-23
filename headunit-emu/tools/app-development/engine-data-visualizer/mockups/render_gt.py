#!/usr/bin/env python3
"""VIEW_MODE_ENGINEDATA — v5 'GR Motorsport Telemetry' (fusion of the 2 user refs).
Layout: RPM arc with multicolor shift-LEDs on top, digital RPM inside the arc,
gear badge + speed + ODO in the center, telemetry panels left/right,
bottom chip row (temps/fuel/battery/steering/clock).
Carbon background. Real sources marked; GAP = no ANE source (CAN helper pending).
Design 800x480, 4x supersampled."""
import math, os, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter

S = 4
W, H = 800 * S, 480 * S
F = os.path.join(os.environ.get("DEJAVU_FONT_DIR", "/usr/share/fonts/truetype/dejavu"), "")
FONT  = F+"DejaVuSans.ttf"; FONT_B = F+"DejaVuSans-Bold.ttf"; FONT_O = F+"DejaVuSans-BoldOblique.ttf"
if not os.path.exists(FONT_O): FONT_O = FONT_B
CYAN=0x00E5FF; RED=0xEB0A1E; GREEN=0x00E676; AMBER=0xFFC400; BLUE=0x2979FF; PURPLE=0xD500F9
WHITE=0xF2F4F8; GRAY=0x8A93A3; PANEL=0x10131A; DIM=0x7A8291; GAPC=0xFF5252

def fnt(size, style="b"):
    return ImageFont.truetype({"r":FONT,"b":FONT_B,"o":FONT_O}[style], size*S)
def hexc(h, a=255): return ((h>>16)&255,(h>>8)&255,h&255,a)

img = Image.new("RGBA", (W,H), (0,0,0,255))
ov = Image.new("RGBA", (W,H), (0,0,0,0))
d = ImageDraw.Draw(ov)

def text(t,x,y,size,color,style="b",anchor="mm",a=255,glow=0):
    if glow:
        layer=Image.new("RGBA",(W,H),(0,0,0,0))
        ImageDraw.Draw(layer).text((x*S,y*S),t,font=fnt(size,style),fill=hexc(color,160),anchor=anchor)
        ov.alpha_composite(layer.filter(ImageFilter.GaussianBlur(glow*S)))
    d.text((x*S,y*S),t,font=fnt(size,style),fill=hexc(color,a),anchor=anchor)

def rect(x,y,w,h,fill=None,outline=None,ow=1,a=255,oa=255):
    if fill is not None: d.rectangle([x*S,y*S,(x+w)*S,(y+h)*S],fill=hexc(fill,a))
    if outline is not None: d.rectangle([x*S,y*S,(x+w)*S,(y+h)*S],outline=hexc(outline,oa),width=max(1,int(ow*S)))

def para(x,y,w,h,skew,color,a=255,outline=None,ow=1):
    pts=[((x+skew)*S,y*S),((x+w+skew)*S,y*S),((x+w-skew)*S,(y+h)*S),((x-skew)*S,(y+h)*S)]
    d.polygon(pts,fill=hexc(color,a))
    if outline is not None: d.polygon(pts,outline=hexc(outline),width=max(1,int(ow*S)))

# --- arco RPM: centro (400,430) radio 390, x de LED 110..690 ---
ACX, ACY, AR = 400, 430, 390
def phi_for_x(x): return math.degrees(math.asin((x-ACX)/AR))
def arc_pt(phi_deg, r):
    rad=math.radians(phi_deg); return (ACX+r*math.sin(rad), ACY-r*math.cos(rad))
def arc_band(phi_a, phi_b, r, wdt, color, a=255, steps=40, glow=0):
    def strip():
        pts=[]
        for i in range(steps+1):
            p=phi_a+(phi_b-phi_a)*i/steps; pts.append(arc_pt(p,r+wdt/2))
        for i in range(steps+1):
            p=phi_b-(phi_b-phi_a)*i/steps; pts.append(arc_pt(p,r-wdt/2))
        return [(x*S,y*S) for x,y in pts]
    if glow:
        layer=Image.new("RGBA",(W,H),(0,0,0,0))
        ImageDraw.Draw(layer).polygon(strip(),fill=hexc(color,150))
        ov.alpha_composite(layer.filter(ImageFilter.GaussianBlur(glow*S)))
    d.polygon(strip(),fill=hexc(color,a))

def carbon_bg():
    for yy in range(H):
        t=yy/H
        d.line([(0,yy),(W,yy)],fill=(int(17-10*t),int(18-10*t),int(23-13*t),255))
    for k in range(-H, W+S, 7*S):
        d.line([(k,0),(k+H,H)],fill=hexc(0xFFFFFF,6),width=1*S)
        d.line([(W-k,0),(W-k-H,H)],fill=hexc(0x000000,40),width=1*S)

def panel(x,y,w,h,label,value,unit="",border=CYAN,vcolor=WHITE,bar=None,barcolor=CYAN,gap=False,vstyle="b",vsize=19):
    rect(x,y,w,h,fill=PANEL,a=235,outline=border,ow=1.4)
    text(label,x+8,y+11,9,GRAY,"b","lm")
    if gap: text("[GAP]",x+w-6,y+9,8,GAPC,"b","rm",200)
    vw=d.textlength(value,font=fnt(vsize,vstyle))/S
    text(value,x+8,y+h-(14 if bar is not None else h/2),vsize,vcolor,vstyle,"lm")
    if unit: text(unit,x+10+vw,y+h-(14 if bar is not None else h/2)+2,10,GRAY,"b","lm")
    if bar is not None:
        rect(x+8,y+h-8,w-16,3,fill=0x23252B)
        rect(x+8,y+h-8,(w-16)*bar,3,fill=barcolor)

def led_arc(lit_frac, demo):
    n=28
    def col(i): return GREEN if i<7 else (AMBER if i<14 else (RED if i<21 else (BLUE if i<25 else PURPLE)))
    lit=int(lit_frac*n) if demo else 0
    # banda rojo de corte 7.4-8
    pa=phi_for_x(110+(7.4/8)*580); pb=phi_for_x(690)
    arc_band(pa,pb,AR,7,0xFF1744,235,glow=4)
    # banda cian de RPM actual
    if demo and lit_frac>0:
        arc_band(phi_for_x(110), phi_for_x(110+lit_frac*580), AR-12, 4, CYAN, 200, glow=2)
    for i in range(n):
        x=110+(i/(n-1))*580; y=ACY-math.sqrt(AR*AR-(x-ACX)**2)
        on=i<lit
        if on:
            layer=Image.new("RGBA",(W,H),(0,0,0,0))
            ImageDraw.Draw(layer).ellipse([(x-8)*S,(y-8)*S,(x+8)*S,(y+8)*S],fill=hexc(col(i),170))
            ov.alpha_composite(layer.filter(ImageFilter.GaussianBlur(3*S)))
        r=5.5
        d.ellipse([(x-r)*S,(y-r)*S,(x+r)*S,(y+r)*S],fill=hexc(col(i) if on else 0x23252B),outline=hexc(0x3A3F4A,180),width=1*S)
    # numbers 0..8 + x1000 RPM
    for nn in range(9):
        x=110+(nn/8)*580; phi=phi_for_x(x); px,py=arc_pt(phi,AR-26)
        text(str(nn),px,py,13,WHITE,"b")
    text("x1000 RPM",714,188,9,GRAY,"b","lm")
    # pointer RPM actual
    if demo:
        px,py=arc_pt(phi_for_x(110+lit_frac*580),AR)
        d.ellipse([(px-3)*S,(py-3)*S,(px+3)*S,(py+3)*S],fill=hexc(WHITE))

def render(demo, path):
    global ov,d
    carbon_bg()
    # title
    text("GR86  ///  MOTORSPORT TELEMETRY",400,14,15,WHITE,"o")
    para(300,24,200,3,6,RED)

    led_arc(3250/8000, demo)

    # RPM digital dentro del arco
    if demo:
        text("3250",400,98,32,WHITE,"o",glow=6)
        text("RPM · corte 7400",400,124,10,GRAY,"b")
        text("[helper CAN 0x040 pendiente — sin fuente en ANE]",400,138,8,DIM,"r")
    else:
        text("----",400,98,32,DIM,"o")
        text("RPM · corte 7400",400,124,10,GRAY,"b")
        text("[helper CAN 0x040 pendiente — sin fuente en ANE]",400,138,8,DIM,"r")

    # columna central: marcha + velocidad + odo
    gx,gy,gw,gh=348,196,104,64
    if demo:
        para(gx,gy,gw,gh,14,0x1A0D10,outline=0xFF1744,ow=2)
        layer=Image.new("RGBA",(W,H),(0,0,0,0))
        ImageDraw.Draw(layer).polygon([((gx+14)*S,gy*S),((gx+gw+14)*S,gy*S),((gx+gw-14)*S,(gy+gh)*S),((gx-14)*S,(gy+gh)*S)],outline=hexc(0xFF1744,120),width=3*S)
        ov.alpha_composite(layer.filter(ImageFilter.GaussianBlur(4*S)))
        text("N",400+7,gy+gh/2,42,WHITE,"o",glow=5)
    else:
        para(gx,gy,gw,gh,14,0x14161C,outline=0x3A3F4A,ow=2)
        text("--",400+7,gy+gh/2,42,DIM,"o")
    text("MARCHA",400,272,10,GRAY,"b")
    if demo:
        text("87",400,306,44,WHITE,"o",glow=7)
        text("km/h",400,338,12,GRAY,"b")
        text("ODO  48210 km",400,360,12,0xC9D3DE,"b")
    else:
        text("--",400,306,44,DIM,"o",glow=3)
        text("RAW",400,338,12,GRAY,"b")
        text("ODO  ----- km",400,360,12,0xC9D3DE,"b")

    # columna izquierda
    panel(24,196,164,52,"TIRE  [can_param]","36","PSI",bar=36/50,barcolor=GREEN) if demo else panel(24,196,164,52,"TIRE  [can_param]","--","RAW")
    # IG/ACC caja roja partida
    ix,iy,iw,ih=24,256,164,42
    for j,(nm,on) in enumerate([("IG",demo),("ACC",demo)]):
        cx=ix+j*(iw/2)
        if on:
            rect(cx+2,iy,iw/2-4,ih,fill=0xB0071A,outline=0xFF1744,ow=1.6)
            text(nm,cx+iw/4,iy+ih/2,14,WHITE,"b")
        else:
            rect(cx+2,iy,iw/2-4,ih,fill=0x1A1C22,outline=0x3A3F4A,ow=1.4)
            text(nm,cx+iw/4,iy+ih/2,14,DIM,"b")
    # LOW FUEL
    if demo:
        rect(24,306,164,34,fill=0x1A1C22,outline=0x3A3F4A,ow=1.4)
        text("LOW FUEL",106,323,12,DIM,"b")
    else:
        rect(24,306,164,34,fill=0x1A1C22,outline=0x3A3F4A,ow=1.4)
        text("LOW FUEL",106,323,12,DIM,"b")
    panel(24,348,164,52,"OUTSIDE  [climate]","12","°C",bar=0.3) if demo else panel(24,348,164,52,"OUTSIDE  [climate]","--","")
    panel(24,408,164,0,"","",0) if False else None  # (reservado)

    # columna derecha
    panel(612,196,164,44,"TRANS  [can_param]","2") if demo else panel(612,196,164,44,"TRANS  [can_param]","--")
    # AVH · HBA
    rect(612,248,164,44,fill=PANEL,a=235,outline=CYAN,ow=1.4)
    text("AVH",632,270,9,GRAY,"b","lm"); text("HBA",716,270,9,GRAY,"b","lm")
    text("0" if demo else "--",672,270,17,WHITE if demo else DIM,"b")
    text("0" if demo else "--",756,270,17,WHITE if demo else DIM,"b")
    # CAN STATUS
    rect(612,300,164,58,fill=PANEL,a=235,outline=CYAN,ow=1.4)
    if demo:
        text("ACTIVE",694,318,16,GREEN,"b",glow=4)
        text("DU_VehicleParamInfoReq · bus VI",694,340,8,GRAY,"r")
    else:
        text("CONECTANDO...",694,318,13,AMBER,"b")
        text("DU_VehicleParamInfoReq · bus VI",694,340,8,GRAY,"r")
    panel(612,366,164,42,"BATT 12V  [sysinfo SINF]","13.8","V",bar=0.7) if demo else panel(612,366,164,42,"BATT 12V  [sysinfo SINF]","--","")

    # fila inferior de chips
    chips=[("OIL TEMP","92","°C",True),("WATER TEMP","88","°C",True),("OIL PRESS","3.8","BAR",True),
           ("FUEL","42","%",True),("STR ANG","0","°",False),("CLOCK","--:--","",False)]
    cw,ch=122,38
    for i,(lb,vl,un,gap) in enumerate(chips):
        x=12+i*(cw+7); y=434
        rect(x,y,cw,ch,fill=PANEL,a=235,outline=0x3A3F4A if not demo else CYAN,ow=1.2)
        if gap: text("[GAP]",x+cw-5,y+8,7,GAPC,"b","rm",190)
        text(lb,x+7,y+10,8,GRAY,"b","lm")
        text(vl if demo else "--",x+7,y+26,14,WHITE if demo else DIM,"b","lm")
        if un and demo: text(un,x+7+d.textlength(vl,font=fnt(14,"b"))/S+4,y+27,9,GRAY,"b","lm")

    out=Image.alpha_composite(img,ov).convert("RGB").resize((1600,960),Image.LANCZOS)
    out.save(path); print("ok:",path)

# Output dir: next to this script by default; override with argv[1].
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
os.makedirs(OUT, exist_ok=True)
render(True, os.path.join(OUT, "enginedata_gt_demo.png"))
render(False, os.path.join(OUT, "enginedata_gt_inicial.png"))
