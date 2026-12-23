"""Erzeugt die eigene Roger-Cockpit-Schrift (nur Grossbuchstaben, Ziffern).

Alle Zeichen sind hier als Linienzuege selbst gezeichnet, es steckt keine fremde Schrift drin.
Aufruf: python tools/build_font.py  -> tools/roger.woff
"""
import math
from pathlib import Path
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

W, H, S, C, SL = 760, 700, 150, 120, 0.21   # Breite, Hoehe, Strichstaerke, Fase, Neigung
h = S / 2
L, R, B, T, M = h, W - h, h, H - h, H / 2
X = W / 2
BOX = [(L+C,B),(R-C,B),(R,B+C),(R,T-C),(R-C,T),(L+C,T),(L,T-C),(L,B+C),(L+C,B)]
A = [(L,0),(L,T-C),(L+C,T),(R-C,T),(R,T-C),(R,0)]
U = [(L,H),(L,B+C),(L+C,B),(R-C,B),(R,B+C),(R,H)]
SS = [(L,B),(R-C,B),(R,B+C*.8),(R,M-C*.8),(R-C,M),(L+C,M),(L,M+C*.8),(L,T-C*.8),(L+C,T),(W,T)]
P = [(L,0),(L,T),(R-C,T),(R,T-C),(R,M-20+C*.7),(R-C,M-50),(L,M-50)]
G = {
 'A':[A,[(L,M-60),(R,M-60)]],
 'B':[[(L,B),(R-C,B),(R,B+C*.8),(R,M-C*.7),(R-C*.7,M),(L,M)],[(R-C*.7,M),(R,M+C*.7),(R,T-C*.8),(R-C,T),(L,T)],[(L,0),(L,H)]],
 'C':[[(W,B),(L+C,B),(L,B+C),(L,T-C),(L+C,T),(W,T)]],
 'D':[[(L,B),(R-C,B),(R,B+C),(R,T-C),(R-C,T),(L,T),(L,B),(R-C,B)]],
 'E':[[(W,B),(L,B),(L,T),(W,T)],[(L,M),(W-60,M)]],
 'F':[[(L,0),(L,T),(W,T)],[(L,M),(W-60,M)]],
 'G':[[(W,T),(L+C,T),(L,T-C),(L,B+C),(L+C,B),(R,B),(R,M),(X,M)]],
 'H':[[(L,0),(L,H)],[(R,0),(R,H)],[(L,M),(R,M)]],
 'I':[[(L,0),(L,H)]],
 'J':[[(R,H),(R,B+C),(R-C,B),(L+C,B),(L,B+C),(L,B+C+70)]],
 'K':[[(L,0),(L,H)],[(L,M),(X-30,M),(R-10,H)],[(X-30,M),(R-10,0)]],
 'L':[[(L,H),(L,B),(W,B)]],
 'M':[[(L,0),(L,T),(L+90,T),(X+40,M-20),(W-10,T),(W+80-h+0,T),(W+80-h,0)]],
 'N':[[(L,0),(L,T),(L+110,T),(R-110,B),(R,B),(R,H)]],
 'O':[BOX],'P':[P],
 'Q':[BOX,[(X+60,M-60),(W,-40)]],
 'R':[P,[(X,M-50),(R-10,0)]],
 'S':[SS],
 'T':[[(0,T),(W,T)],[(X,0),(X,T)]],
 'U':[U],
 'V':[[(L,H),(L+30,M),(X,B-10),(R-30,M),(R,H)]],
 'W':[[(L,H),(L,B),(L+90,B),(X+40,M+20),(W-10,B),(W+80-h,B),(W+80-h,H)]],
 'X':[[(L,0),(R,H)],[(L,H),(R,0)]],
 'Y':[[(L,H),(L,M+60),(L+C,M-30),(R-C,M-30),(R,M+60),(R,H)],[(X,0),(X,M-30)]],
 'Z':[[(0,T),(R-10,T),(L+10,B),(W,B)]],
 '0':[BOX],
 '1':[[(20,T-90),(150,T),(230,T),(230,0)]],
 '2':[[(0,T),(R-C,T),(R,T-C*.8),(R,M+C*.8),(R-C,M),(L+C,M),(L,M-C*.8),(L,B),(W,B)]],
 '3':[[(0,B),(R-C,B),(R,B+C),(R,T-C),(R-C,T),(0,T)],[(90,M),(R,M)]],
 '4':[[(L,H),(L,M-60),(W,M-60)],[(R-60,0),(R-60,H)]],
 '5':[[(L,B),(R-C,B),(R,B+C*.8),(R,M-C*.8),(R-C,M),(L,M),(L,T),(W,T)]],
 '6':[[(W-40,T),(L+C,T),(L,T-C),(L,B+C),(L+C,B),(R-C,B),(R,B+C*.8),(R,M-C*.8),(R-C,M),(L,M)]],
 '7':[[(0,T),(R,T),(R,T-90),(X-40,0)]],
 '8':[BOX,[(L,M),(R,M)]],
 '9':[[(40,B),(R-C,B),(R,B+C),(R,T-C),(R-C,T),(L+C,T),(L,T-C*.8),(L,M+C*.8),(L+C,M),(R,M)]],
 '-':[[(40,M),(340,M)]],
 '+':[[(40,M),(480,M)],[(260,M-220),(260,M+220)]],
 '.':[[(0,h),(S,h)]],
 ':':[[(0,h+60),(S,h+60)],[(0,M+120),(S,M+120)]],
 '/':[[(0,0),(300,H)]],
}
DOTS = [[(X-190,H+110),(X-60,H+110)],[(X+60,H+110),(X+190,H+110)]]
for u, b in (('Ä','A'),('Ö','O'),('Ü','U')):
    G[u] = G[b] + DOTS
ADV = {'I':S,'1':292,'-':380,'+':520,'.':S,':':S,'/':300,'M':W+80,'W':W+80}

def offset(pts, d):
    closed = pts[0] == pts[-1]
    p = pts[:-1] if closed else pts
    n = len(p); out = []
    def nrm(a, b):
        l = math.hypot(b[0]-a[0], b[1]-a[1]); return (-(b[1]-a[1])/l, (b[0]-a[0])/l)
    for i in range(n):
        prv = nrm(p[i-1], p[i]) if closed or i > 0 else None
        nxt = nrm(p[i], p[(i+1) % n]) if closed or i < n-1 else None
        a = prv or nxt; b = nxt or prv
        k = 1 + a[0]*b[0] + a[1]*b[1]
        out.append((p[i][0]+d*(a[0]+b[0])/k, p[i][1]+d*(a[1]+b[1])/k))
    return out, closed

def area(c):
    return sum(c[i-1][0]*c[i][1]-c[i][0]*c[i-1][1] for i in range(len(c)))

def glyph(strokes):
    pen = TTGlyphPen(None)
    def put(c, outer):
        if (area(c) < 0) != outer: c = c[::-1]     # aussen im Uhrzeigersinn
        c = [(round(60+x+y*SL), round(y)) for x, y in c]
        pen.moveTo(c[0]); [pen.lineTo(q) for q in c[1:]]; pen.closePath()
    for s in strokes:
        a, closed = offset(s, h); b, _ = offset(s, -h)
        if closed:
            big, small = sorted((a, b), key=lambda c: -abs(area(c)))
            put(big, True); put(small, False)
        else:
            put(a + b[::-1], True)
    return pen.glyph()

glyphs = {'.notdef': TTGlyphPen(None).glyph(), 'space': TTGlyphPen(None).glyph()}
adv = {'.notdef': (400, 0), 'space': (330, 0)}
cmap = {32: 'space', 160: 'space'}
for ch, st in G.items():
    name = 'u%04X' % ord(ch)
    glyphs[name] = glyph(st); adv[name] = (ADV.get(ch, W) + 110, 0)
    cmap[ord(ch)] = name
    if ch.lower() != ch: cmap[ord(ch.lower())] = name
fb = FontBuilder(1000, isTTF=True)
fb.setupGlyphOrder(list(glyphs)); fb.setupCharacterMap(cmap); fb.setupGlyf(glyphs)
adv = {k: (w, fb.font['glyf'][k].xMin if fb.font['glyf'][k].numberOfContours else 0) for k, (w, _) in adv.items()}
fb.setupHorizontalMetrics(adv); fb.setupHorizontalHeader(ascent=930, descent=-200)
fb.setupNameTable({'familyName': 'Roger Cockpit', 'styleName': 'Regular'})
fb.setupOS2(sTypoAscender=930, sTypoDescender=-200, usWinAscent=930, usWinDescent=200); fb.setupPost()
fb.font.flavor = 'woff'
out = Path(__file__).resolve().parents[1] / "tools/roger.woff"
fb.save(out); print(out, out.stat().st_size, 'Bytes')
