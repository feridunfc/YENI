"""Plan geometry for a model column footprint and the TS 500 Fig. 8.5 alternatives."""
from collections import Counter, defaultdict
from math import hypot

TOL = 1e-7


def pairs(ring):
    return zip(ring, ring[1:]+ring[:1])


def point_inside(point, ring):
    x, y = point
    return sum((a[1] > y) != (b[1] > y) and x < (b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]
               for a,b in pairs(ring)) % 2 == 1


def boundary(cells, xyz):
    counts = Counter(tuple(sorted((a,b))) for nodes in cells.values() for a,b in pairs(nodes))
    if any(v > 2 for v in counts.values()):
        raise ValueError("Nonmanifold mat mesh")
    edges = {k for k,v in counts.items() if v == 1}
    neighbors = defaultdict(set)
    for a,b in edges:
        neighbors[a].add(b)
        neighbors[b].add(a)
    if any(len(adj) != 2 for adj in neighbors.values()):
        raise ValueError("Unclosed mat boundary")
    rings = []
    todo = set(edges)
    while todo:
        first, current = min(todo)
        ring = [first]
        while True:
            todo.remove(tuple(sorted((ring[-1],current))))
            if current == first:
                break
            nxt, = neighbors[current]-{ring[-1]}
            ring.append(current)
            current = nxt
        rings.append(ring)
    paths = [[xyz[n][:2] for n in ring] for ring in rings]
    holes = {tuple(sorted((a,b))) for i,ring in enumerate(rings)
             if sum(point_inside(paths[i][0], other) for j,other in enumerate(paths) if i != j) % 2
             for a,b in pairs(ring)}
    return edges, paths, holes


def local_xy(p, origin, axes):
    x, y = p[0]-origin[0], p[1]-origin[1]
    return [x*u[0]+y*u[1] for u in axes]


def global_xy(x, y, origin, axes):
    return [origin[i]+x*axes[0][i]+y*axes[1][i] for i in range(2)]


def rectangle(box):
    x0,x1,y0,y1 = box
    return [(x0,y0),(x1,y0),(x1,y1),(x0,y1)]


def critical_perimeter(bx, by, d, segments):
    """Rectangular column in local 2/3. Open sides end at the actual free edge."""
    if min(bx,by,d)<=0:
        raise ValueError("Positive section dimensions and effective depth required")
    if max(bx,by)>3*min(bx,by):
        return None, "Uzun yükleme alanının azaltılmış çevresi (TS 500 Şekil 8.4b)"
    hx, hy = (bx+d)/2, (by+d)/2
    initial = [-hx,hx,-hy,hy]
    free = defaultdict(list)
    for a,b,kind in segments:
        # Only nearby boundaries can shorten or truncate this column's perimeter.
        dx = max(0., min(a[0],b[0])-bx/2, -bx/2-max(a[0],b[0]))
        dy = max(0., min(a[1],b[1])-by/2, -by/2-max(a[1],b[1]))
        if kind == "opening" and hypot(dx,dy) <= 5*d+TOL:
            return None, "Boşluk teğetleriyle azaltılmış kritik çevre (TS 500 Şekil 8.4a)"
        if kind == "interface":
            if dx <= d/2+TOL and dy <= d/2+TOL:
                return None, "Kalınlık geçişindeki ortak kritik kesit ve etkin derinlik"
            continue
        if kind != "free" or max(dx,dy) > max(bx,by)+d:
            continue
        axis = next((i for i in (0,1) if abs(a[i]-b[i]) < TOL), None)
        if axis is None:
            return None, "Eğik serbest kenarda kısa kritik çevre"
        level = round((a[axis]+b[axis])/2,7)
        free[axis,level].append(sorted((a[1-axis],b[1-axis])))
    options = []
    for (axis,level),spans in free.items():
        half = (hy,hx)[axis]
        intervals = []
        for lo,hi in sorted(spans):
            if not intervals or lo > intervals[-1][1]+TOL:
                intervals.append([lo,hi])
            else:
                intervals[-1][1] = max(intervals[-1][1],hi)
        if any(lo <= -half+TOL and hi >= half-TOL for lo,hi in intervals):
            options.append((2*axis+int(level>0),level))
        elif abs(level)<=(hx,hy)[axis]+TOL and any(lo<half-TOL and hi>-half+TOL for lo,hi in intervals):
            return None, "Kısmi veya girintili serbest kenarda gerçek kritik çevre"
    choices = [()] + [(p,) for p in options]
    choices.extend((a,b) for i,a in enumerate(options) for b in options[i+1:] if a[0]//2 != b[0]//2)
    candidates = []
    for choice in choices:
        opened = {side for side,level in choice}
        box = list(initial)
        for side,level in choice:
            box[side] = level
        if any((box[side]-level)*(-1 if side%2==0 else 1) > TOL for side,level in options):
            continue
        x, y = box[1]-box[0], box[3]-box[2]
        if min(x,y) <= 0:
            continue
        length = sum(w for side,w in enumerate((y,y,x,x)) if side not in opened)
        candidates.append((length, sorted(opened), box))
    if not candidates:
        return None, "Serbest kenarda geçerli kritik çevre"
    up, opened, box = min(candidates)
    return {"up_m": up, "box": box, "open_sides": opened,
            "branch": ("İç", "Kenar", "Köşe")[len(opened)]}, None
