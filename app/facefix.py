"""One tracked, square H3 detail window. Coordinates refer to the 24 fps guide."""
import math

from pipeline import check_stop, ff, probe, require, say


def bounds(gray, w, h):
    """Nonzero extents in full pixels for a Vision quarter-size matte."""
    left, top, right, bottom = w, h, 0, 0
    for y in range(h):
        row = gray[y*w:(y+1)*w]
        end = len(row.rstrip(b"\0"))
        if end:
            top = min(y, top)
            bottom = y+1
            right = max(right, end)
            left = min(left, w-len(row.lstrip(b"\0")))
    if bottom:
        return left*4, top*4, right*4, bottom*4


def boxes(plan, tmp):
    w,h,n = plan["width"],plan["height"],plan["count"]
    if plan.get("ellipse"):
        x,y,ew,eh = plan["ellipse"]
        rect = (max(0,math.floor((x-ew/2)*w/100)), max(0,math.floor((y-eh/2)*h/100)),
                min(w,math.ceil((x+ew/2)*w/100)), min(h,math.ceil((y+eh/2)*h/100)))
        return [rect]*n
    path = tmp/"faces.gray"
    size = (w//4)*(h//4)
    require(path.stat().st_size == n*size, "人脸蒙版与源片帧数不符")
    rects = []
    with path.open("rb") as raw:
        for _ in range(n):
            check_stop()
            rects.append(bounds(raw.read(size),w//4,h//4))
    return rects


def track(rects, w, h):
    # A constant field of view prevents detection noise from introducing zoom.
    # Include head and lighting context. Never silently drop part of a subject.
    visible = [i for i,rect in enumerate(rects) if rect]
    require(visible, "未检测到人脸，请手动指定椭圆区域")
    span = max(max(r-l,b-t) for l,t,r,b in (rects[i] for i in visible))
    require(span <= min(w,h), "换脸区域过宽，请改选单张脸、缩小蒙版或关闭局部重绘")
    side = min(min(w,h), max(64,math.ceil(1.6*span/4)*4))
    # Interpolate gaps for the guide only. A blank matte still passes the
    # original frame through untouched when a face leaves the shot.
    centers = [None]*len(rects)
    prev = None
    for i in visible:
        l,t,r,b = rects[i]
        center = ((l+r)/2,(t+b)/2)
        for j in range(0 if prev is None else prev+1, i):
            centers[j] = center if prev is None else tuple(
                x+(y-x)*(j-prev)/(i-prev) for x,y in zip(centers[prev],center))
        centers[i] = center
        prev = i
    centers[prev+1:] = [centers[prev]]*(len(rects)-prev-1)
    def axis(a,size):
        values = []
        for i,rect in enumerate(rects):
            neighborhood = centers[max(0,i-2):i+3]
            center = sum(p[a] for p in neighborhood)/len(neighborhood)
            # Smooth motion but keep this frame's complete feather in view.
            lo,hi = 0,size-side
            if rect:
                lo=max(lo,rect[a+2]-side)
                hi=min(hi,rect[a])
            values.append(2*round(max(lo,min(hi,center-side/2))/2))
        return values
    return side,axis(0,w),axis(1,h)


def expression(samples):
    # Balanced, bounded-depth lookup. Use time (not n, whose origin differs
    # across FFmpeg filters), testing at the midpoint between adjacent frames.
    def tree(first,end):
        if end-first==1:return str(samples[first])
        mid=(first+end)//2
        left,right=tree(first,mid),tree(mid,end)
        return left if left==right else f"if(lt(t,{2*mid-1}/48),{left},{right})"
    return tree(0,len(samples))


def prepare(plan,tmp,guide):
    size=plan["crop_size"]
    side,x,y=track(boxes(plan,tmp),plan["width"],plan["height"])
    xy=f"x='{expression(x)}':y='{expression(y)}'"
    crop=f"crop={side}:{side}:{xy}"
    say(f"STAGE 局部换脸 · 跟踪 {side}×{side} → H3 重绘 {size}×{size}")
    result=tmp/"detail-guide.mp4"
    ff("-i",guide,"-an","-vf",f"{crop},scale={size}:{size}:flags=lanczos,setsar=1",
       "-c:v","libx264","-crf","10","-preset","fast","-pix_fmt","yuv420p",result)
    info=probe(result)[0]
    require(int(info["nb_frames"])==plan["count"] and info["width"]==info["height"]==size,
            "人脸跟踪裁切校验失败")
    return result,(side,xy)
