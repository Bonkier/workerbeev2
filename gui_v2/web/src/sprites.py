# SPDX-License-Identifier: GPL-3.0-or-later
import numpy as np
PAL={".":None,"K":(0x5e,0x3b,0x0e),"N":(0x16,0x14,0x12),"Y":(0xff,0xd2,0x3f),"A":(0xe0,0x9a,0x12),"D":(0x8a,0x55,0x0a),"W":(0xff,0xf6,0xd8),"w":(0xd9,0xcf,0xa8),"R":(0xe5,0x3b,0x3b),"r":(0xa3,0x1f,0x2b),"P":(0xff,0x8f,0x6b),"E":(0xff,0xff,0xff),"G":(0x5a,0x50,0x3c),"g":(0x33,0x2d,0x22),"O":(0xff,0x8a,0x1f),"V":(0x8d,0x70,0xc4)}
# side view, flying right. 16 x 16, hand placed.
BEE16="""
................
....KKK..KKK....
...KWWWKKWWWK...
...KWWWWWWWWK.K.
....KWWWWWWK.K.K
..KKKKWWWWKKKK..
.KYYKKYYKKYYYYK.
KYYYKKYYKKYYYYYK
KYYYKKYYKKYYNYYK
KYYYKKYYKKYYNYYK
KAYYKKYYKKYYYYYK
.KAAKKAAKKAAAAK.
..KKKKKKKKKKKK..
....K..K...K....
................
................
"""
BEE24="""
........................
......KKKK...KKKK.......
.....KWWWWK.KWWWWK......
....KWWWWWWKWWWWWWK.....
....KWWWWWWWWWWWWWK..K.K
....KWWWWWWWWWWWWK..K.K.
.....KWWWWWWWWWWK...K.K.
......KKWWWWWWKKKKKKKK..
...KKKKKKWWKKKKKYYYYYYK.
..KYYYKKKYYYKKKYYYYYYYYK
.KYYYYKKKYYYKKKYYYYYYYYK
.KYYYYKKKYYYKKKYYYYNNYYK
KKYYYYKKKYYYKKKYYYYNNYYK
KKYYYYKKKYYYKKKYYYYNNYYK
.KYYYYKKKYYYKKKYYYYYYYYK
.KAYYYKKKYYYKKKYYYYYYYYK
..KAAAKKKAAAKKKAAYYYYYK.
...KKAKKKAAAKKKAAAAAKK..
.....KKKKKKKKKKKKKKK....
.......K...K....K.......
......KK..KK...KK.......
........................
........................
........................
"""
FLAP16="""
................
................
..............K.
...KKKKKKKK..K.K
..KWWWWWWWWKKK..
..KKWWWWWWKKKKK.
.KYYKKWWKKYYYYK.
KYYYKKYYKKYYYYYK
KYYYKKYYKKYYNYYK
KYYYKKYYKKYYNYYK
KAYYKKYYKKYYYYYK
.KAAKKAAKKAAAAK.
..KKKKKKKKKKKK..
....K..K...K....
................
................
"""
HAT16="""
............KKK.
...........KRRWW
..........KRRRWW
.........KRRRRRK
.........KRRRRRK
........KWWWWWWK
........KKKKKKKK
"""
HAT24="""
........................
..................KKK...
................KKRRKWW.
...............KRRRRRWWK
..............KRRRRRRKK.
..............KRRRRRRRK.
.............KRRRRRRRRK.
.............KWWWWWWWWWK
.............KWWWWWWWWWK
..............KKKKKKKKK.
"""
CANE="""
.RWR.
W...W
R...R
W....
R....
W....
R....
W....
R....
"""
# the bee that gives the tips: top hat and monocle, in December snow on the hat and the candy cane as a stick
PAL.update({"o":(0xa8,0x9a,0x7c),"H":(0x3a,0x33,0x29),"h":(0x6b,0x60,0x4a),"J":(0x26,0x21,0x1b),"L":(0xd8,0xef,0xf5),"l":(0xa9,0xd3,0xe0),"B":(0xc8,0x34,0x34),"b":(0x8e,0x1f,0x2b)})
TOPHAT24="""
.oooooooooo.
.ohhHHHHHJo.
..ohHHHHJo..
..ohHHHHJo..
..ohHHHHJo..
..ohHHHHJo..
..oWWWWWwo..
..oWWWWWwo..
oooHHHHHHooo
ohhhHHHHHHJo
.oooooooooo.
"""
SNOWHAT24="""
..EE.EEE.E..
.EEEEEEEEEE.
.ohhHHHHHJo.
..ohHHHHJo..
..ohHHHHJo..
..ohHHHHJo..
..oBBBBBbo..
..oBBBBBbo..
EEEHHHHHHEEE
ohEEHHHHEEJo
.oooooooooo.
"""
MONOCLE24="""
..KKKK..
.KAAAAK.
KELLLLLK
KELNNLLK
KLLNNLlK
.KLLLlK.
..KKKK..
"""
CHAIN24=((22,20,"W"),(23,21,"A"),(24,22,"W"),(24,23,"A"),(23,24,"W"),(22,25,"A"),(21,25,"W"),(20,24,"A"),(19,23,"W"),(18,22,"A"))
SNOWCHAIN24=((22,20,"W"),(22,21,"A"),(22,22,"W"),(21,23,"A"),(20,24,"W"),(19,24,"A"),(18,23,"W"))
# the same bee with its wings down
FLAP24="""
........................
........................
........................
....KKKKKKKKKKKK........
...KWWWWWWWWWWWWKK......
...KWWWWWWWWWWWWWK......
....KKWWWWWWWWWKKK......
......KKWWWWWWKKKKKKKK..
"""
def arr(t):
    rows=[r for r in t.strip("\n").split("\n")]; w=max(map(len,rows)); a=np.zeros((len(rows),w,4),np.uint8)
    for y,r in enumerate(rows):
        for x,c in enumerate(r):
            p=PAL.get(c)
            if p: a[y,x]=(p[2],p[1],p[0],255)
    return a
def over(a,b):
    a=a.copy(); h,w=b.shape[:2]; m=b[:,:,3]>0; a[:h,:w][m]=b[m]; return a
def put(a,b,x,y):
    a=a.copy(); h,w=b.shape[:2]; m=b[:,:,3]>0; a[y:y+h,x:x+w][m]=b[m]; return a
def dots(a,l):
    a=a.copy()
    for x,y,c in l: a[y,x]=(*PAL[c][::-1],255)
    return a
def gent24(snow=False,flap=False):
    b=arr(BEE24)[:22]
    if flap: b[:8]=arr(FLAP24)
    b[4:7,19:24]=0; a=np.zeros((26,30 if snow else 27,4),np.uint8); a[4:26,:24]=b
    a=put(a,arr(MONOCLE24),16,13)
    if snow: a=put(a,arr(CANE),25,16)
    return put(dots(a,SNOWCHAIN24 if snow else CHAIN24),arr(SNOWHAT24 if snow else TOPHAT24),14,1)
def big2(a):
    """twice the size, slanted edges kept as edges"""
    p=np.pad(a,1,mode="edge"); B,D,F,H=p[:-2,1:-1],p[1:-1,:-2],p[1:-1,2:],p[2:,1:-1]; c=(B!=H)&(D!=F); o=a.repeat(2,0).repeat(2,1)
    for y,x,m,v in((0,0,D==B,D),(0,1,B==F,F),(1,0,D==H,D),(1,1,H==F,F)): o[y::2,x::2]=np.where(c&m,v,a)
    return o
def lean(a,deg,n=40):
    """turned on its own pixel grid: nose down for a positive angle, in a square of n"""
    h,w=a.shape[:2]; f=np.zeros((n,n,4),np.uint8); f[(n-h)//2:(n-h)//2+h,(n-w)//2:(n-w)//2+w]=a
    if not deg: return f
    i=f.astype(np.uint32); i=i[:,:,0]|i[:,:,1]<<8|i[:,:,2]<<16|i[:,:,3]<<24
    for _ in range(3): i=big2(i)
    r=np.deg2rad(deg); y,x=np.mgrid[0:n,0:n]+.5-n/2; u,v=x*np.cos(r)+y*np.sin(r),y*np.cos(r)-x*np.sin(r)
    q=lambda t:np.clip(((t+n/2)*8).astype(int),0,n*8-1); s=i[q(v),q(u)]; return np.stack([s>>k&255 for k in(0,8,16,24)],2).astype(np.uint8)
LEAN=(-34,-23,-11,0,11,23,34)
def flight(snow=False):
    """the bee over the game: a row for each beat of the wings, a column for each lean"""
    rows=[]
    for down in(False,True):
        b=arr(BEE24)
        if down: b[:8]=arr(FLAP24); b[4:7,19:24]=arr(BEE24)[4:7,19:24]
        if snow: b=over(b,arr(HAT24))
        b[11:14,19:21]=b[11,17]; l=[lean(b[:22],d) for d in LEAN]
        for i,d in enumerate(LEAN):                 # the eye and the cane stay upright whichever way the bee leans
            r=np.deg2rad(d); at=lambda x,y,w,h:(int(round(20+x*np.cos(r)-y*np.sin(r)-w/2)),int(round(20+x*np.sin(r)+y*np.cos(r)-h/2)))
            l[i]=put(l[i],arr("NN\nNN\nNN"),*at(8,1.5,2,3))
            if snow: l[i]=put(l[i],arr(CANE),*at(14,5,5,9))
        rows.append(np.hstack(l))
    return np.vstack(rows)
TAIL="""
......NW
....NNWW
..NNWWWW
NNWWWWWW
..NNWWWW
....NNWW
......NW
"""
def aim(n=21):
    """the cross on what the cursor goes for: a ring and two lines in red, with a dark rim to be seen on red"""
    y,x=np.mgrid[0:n,0:n]-n//2; r=np.hypot(x,y); m=(abs(r-6)<.55)|((x==0)|(y==0))&(abs(x)+abs(y)<9.5)
    p=np.pad(m,1); rim=(p[:-2,1:-1]|p[2:,1:-1]|p[1:-1,:-2]|p[1:-1,2:])&~m; a=np.zeros((n,n,4),np.uint8); a[rim]=(0x12,0x14,0x16,255); a[m]=(0x5c,0x6a,0xff,255); return a
def cap(w=64,h=6,seed=4):
    """a strip of snow lying on an edge, seamless from side to side"""
    r=np.random.RandomState(seed); hs=[2]
    for _ in range(w-1): hs.append(int(np.clip(hs[-1]+r.choice([-1,0,0,0,1]),1,h-1)))
    hs[-3:]=[2,2,2]; a=np.zeros((h,w,4),np.uint8)
    for x,n in enumerate(hs): a[h-n:,x]=(0xd8,0xf6,0xff,255)
    return a
def up(a,k): return a.repeat(k,0).repeat(k,1)
def svg(a):
    h,w=a.shape[:2]; out=[]
    for y in range(h):
        x=0
        while x<w:
            if a[y,x,3]:
                c=tuple(a[y,x,:3]); n=1
                while x+n<w and a[y,x+n,3] and tuple(a[y,x+n,:3])==c: n+=1
                out.append(((c[2],c[1],c[0]),x,y,n)); x+=n
            else: x+=1
    by={}
    for c,x,y,n in out: by.setdefault(c,[]).append(f"M{x} {y}h{n}v1h-{n}z")
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="256" height="{256*h//w}" shape-rendering="crispEdges">'+"".join(f'<path fill="#{c[0]:02x}{c[1]:02x}{c[2]:02x}" d="{"".join(p)}"/>' for c,p in by.items())+"</svg>"

_rgb=lambda s: np.array([int(s[4:6],16),int(s[2:4],16),int(s[:2],16),255],np.uint8)
CELL=dict(wall=_rgb("8a550a"),red=_rgb("ff6a5c"),honey=_rgb("e8a21a"),hi=_rgb("ffd23f"),mid=_rgb("f4b92c"),lo=_rgb("c9850f"),dk=_rgb("ad6f0c"),top=_rgb("ffe48a"),void=_rgb("231c14"),vhi=_rgb("382d1f"),vlo=_rgb("1a150f"))
def _hexmask(w,h,t,r):
    y=np.arange(h)[:,None]; x=np.arange(w)[None]; hw=np.minimum(w//2-t,2*(np.minimum(y-r,h-1-r-y)+1)); d=np.where(x<w//2,w//2-x,x-w//2+1); return (d<=hw)&(hw>0)
def hexcell(level=1.0,failed=False,w=64):
    """A pointy-top cell in flat facets, one for each of its six sides; one pixel here is two on the screen."""
    h=w*9//8; s=w//4; t=r=3 if w>=48 else 2; g=q=t; C=CELL
    a=np.zeros((h,w,4),np.uint8); y,x=np.mgrid[:h,:w]; o,n,b=_hexmask(w,h,0,0),_hexmask(w,h,t,r),_hexmask(w,h,t+g,r+q); rim=n&~b
    a[o]=C["red" if failed else "wall"]; L=x<w//2; U=y<h//2
    side=rim&((x<t+g)|(x>=w-t-g))&(y>=s+r-1)&(y<=h-s-r)
    def paint(m,body,ul,ur,le,ri,ll,lr):
        for k,z in((b,body),(rim&~side&U&L,ul),(rim&~side&U&~L,ur),(side&L,le),(side&~L,ri),(rim&~side&~U&L,ll),(rim&~side&~U&~L,lr)): a[k&m]=C[z]
    paint(np.ones_like(o),"void","vlo","vlo","vlo","vhi","vhi","vhi")
    if level>0:
        top=h-r-int(round((h-2*r)*level)); paint(n&(y>=top),"honey","hi","mid","hi","lo","lo","dk")
        if level<1: a[n&(y>=top)&(y<top+(2 if w>=48 else 1))]=C["top"]
        else:
            for i in range(w//10): a[s+r+q+1-i-w//16:][:2 if w>=48 else 1,t+g+w//16+2*i:][:,:2]=C["top"]
    return a
def hexring(w=64):
    """The outline the cursor lays around a cell: a mask, one pixel past the wall and two on it."""
    h=w*9//8; a=np.zeros((h+4,w+4,4),np.uint8); o=_hexmask(w+4,h+4,1,1); n=_hexmask(w+4,h+4,4,4); a[o&~n]=(255,255,255,255); return a
BAY=np.array([[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]])/16.0
RAMP=np.array([[0x16,0x14,0x12],[0x4d,0x37,0x10],[0xa3,0x6c,0x0f],[0xf0,0xb0,0x28],[0xff,0xf0,0xc4]],float)
def fourtone(im,cv2,gamma=.85):
    g=cv2.cvtColor(im[:,:,:3],cv2.COLOR_BGR2GRAY).astype(float); lo,hi=np.percentile(g,2),np.percentile(g,98.5); g=np.clip((g-lo)/max(1,hi-lo),0,1)**gamma
    h,w=g.shape; t=np.tile(BAY,(h//4+1,w//4+1))[:h,:w]; n=len(RAMP)-1; i=np.clip(np.floor(g*n+t*.999-0.02),0,n).astype(int)
    out=RAMP[i][:,:,::-1].astype(np.uint8)
    if im.shape[2]==4: out=np.dstack([out,(im[:,:,3]>110).astype(np.uint8)*255])
    return out
