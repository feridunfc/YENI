"""Integrate signed nodal pressure inside a rectangular punching perimeter in plan."""
from math import fsum, isclose

# Five-point Gauss–Legendre on [0,1]. The Duffy map below integrates each clipped triangle.
_GAUSS = ((.046910077030668, .118463442528095), (.230765344947158, .239314335249683),
          (.5, .284444444444444), (.769234655052842, .239314335249683), (.953089922969332, .118463442528095))


def _clip(polygon, axis, limit, sign):
    kept = []
    previous = polygon[-1]
    for current in polygon:
        a = sign * (previous[axis] - limit)
        b = sign * (current[axis] - limit)
        if (a < 0) != (b < 0):
            fraction = a / (a - b)
            kept.append(tuple(x + fraction*(y-x) for x,y in zip(previous, current)))
        if b >= 0:
            kept.append(current)
        previous = current
    return kept


def _interpolate(corners, x, y):
    """Linear T3 or isoparametric Q4 shape functions in the parent cell."""
    a, b = corners[:2]
    last = corners[-1]
    mixed = (tuple(a[i]-b[i]+corners[2][i]-last[i] for i in range(3))
             if len(corners) == 4 else (0., 0., 0.))
    du = tuple(b[i]-a[i] for i in range(3))
    dv = tuple(last[i]-a[i] for i in range(3))
    u = v = .5
    for _ in range(16):
        rx = x-a[0]-u*du[0]-v*dv[0]-u*v*mixed[0]
        ry = y-a[1]-u*du[1]-v*dv[1]-u*v*mixed[1]
        if max(abs(rx), abs(ry)) < 1e-11:
            if not (-1e-8 <= u <= 1+1e-8 and -1e-8 <= v <= 1+1e-8):
                break
            return a[2] + u*du[2] + v*dv[2] + u*v*mixed[2]
        ux, uy = du[0]+v*mixed[0], du[1]+v*mixed[1]
        vx, vy = dv[0]+u*mixed[0], dv[1]+u*mixed[1]
        det = ux*vy-uy*vx
        if abs(det) < 1e-14:
            break
        u += (rx*vy-ry*vx)/det
        v += (ux*ry-uy*rx)/det
    raise ValueError("Unable to locate pressure sample in its parent cell")


def enclosed_soil(cells, half_x, half_y):
    """Cells carry ordered (x, y, q) in m and kPa relative to the column centre."""
    pieces = []
    for name, corners in cells.items():
        poly = [(x,y) for x,y,_ in corners]
        for axis, limit, sign in ((0,-half_x,1), (0,half_x,-1), (1,-half_y,1), (1,half_y,-1)):
            poly = _clip(poly, axis, limit, sign)
            if len(poly) < 3:
                break
        terms = []
        for i in range(1, len(poly)-1):
            a, b, c = poly[0], poly[i], poly[i+1]
            bx, by = b[0]-a[0], b[1]-a[1]
            cx, cy = c[0]-a[0], c[1]-a[1]
            jac = abs(bx*cy-by*cx)
            if jac < 1e-14:
                continue
            for u, wu in _GAUSS:
                for v, wv in _GAUSS:
                    x = a[0]+u*bx+(1-u)*v*cx
                    y = a[1]+u*by+(1-u)*v*cy
                    area = jac*(1-u)*wu*wv
                    force = area * _interpolate(corners, x, y)
                    terms.append((area, force, y*force, -x*force))
        if terms:
            if min(q for _,_,q in corners) < 0:
                raise ValueError("The selected contact cell includes tensile spring pressure")
            area, fz, mx, my = map(fsum, zip(*terms))
            pieces.append({"cell": name, "area_m2": area, "fz_kn": fz, "mx_knm": mx, "my_knm": my})
    area = fsum(p["area_m2"] for p in pieces)
    if not isclose(area, 4*half_x*half_y, rel_tol=1e-9, abs_tol=1e-10):
        raise ValueError("The contact mesh does not cover the complete punching perimeter")
    return pieces, [fsum(p[k] for p in pieces) for k in ("fz_kn", "mx_knm", "my_knm")]
