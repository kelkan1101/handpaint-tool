"""Small unlit renderer for the trial (numpy only, no Blender): mesh + texture -> picture."""
import numpy as np
from PIL import Image


def camera(V, az=-40.0, el=28.0, fov=26.0, zoom=1.0, target=None):
    c = (V.min(0) + V.max(0)) / 2 if target is None else np.asarray(target, float)
    r = np.linalg.norm(V.max(0) - V.min(0)) / 2
    a, e = np.radians(az), np.radians(el)
    d = np.array([np.cos(e) * np.sin(a), -np.cos(e) * np.cos(a), np.sin(e)])
    eye = c + d * r / np.tan(np.radians(fov) / 2) / zoom
    f = -d
    s = np.cross(f, [0, 0, 1.0]); s /= np.linalg.norm(s)
    u = np.cross(s, f)
    return eye, np.stack([s, u, f]), 1 / np.tan(np.radians(fov) / 2)


def gbuffer(mesh, cam, size, ss=2):
    """Per pixel uv + mask at size*ss."""
    V, tris, uv = mesh["V"], mesh["tris"], mesh["uv"]
    eye, R, k = cam
    n = size * ss
    Q = (V - eye) @ R.T
    X = (Q[:, 0] / Q[:, 2] * k * 0.5 + 0.5) * n
    Y = (0.5 - Q[:, 1] / Q[:, 2] * k * 0.5) * n
    iz = 1 / Q[:, 2]
    zb = np.zeros((n, n)); UV = np.zeros((n, n, 2)); M = np.zeros((n, n), bool)
    for t, w in zip(tris, uv):
        x, y, z = X[t], Y[t], iz[t]
        ar = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
        if ar >= -1e-9:           # back face (image y runs down)
            continue
        x0, x1 = max(int(x.min()), 0), min(int(x.max()) + 2, n)
        y0, y1 = max(int(y.min()), 0), min(int(y.max()) + 2, n)
        if x0 >= x1 or y0 >= y1:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        b1 = ((gx - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (gy - y[0])) / ar
        b2 = ((x[1] - x[0]) * (gy - y[0]) - (gx - x[0]) * (y[1] - y[0])) / ar
        b0 = 1 - b1 - b2
        z_ = b0 * z[0] + b1 * z[1] + b2 * z[2]
        ok = (b0 >= -1e-6) & (b1 >= -1e-6) & (b2 >= -1e-6) & (z_ > zb[y0:y1, x0:x1])
        if not ok.any():
            continue
        zb[y0:y1, x0:x1][ok] = z_[ok]
        p = (b0[..., None] * z[0] * w[0] + b1[..., None] * z[1] * w[1] + b2[..., None] * z[2] * w[2]) / z_[..., None]
        UV[y0:y1, x0:x1][ok] = p[ok]
        M[y0:y1, x0:x1] |= ok
    return UV, M


def shade(gb, tex, size, bg=(0.965, 0.955, 0.935)):
    from scipy.ndimage import map_coordinates
    UV, M = gb
    tex = np.asarray(tex, np.float32)
    if tex.ndim == 2:
        tex = np.repeat(tex[..., None], 3, -1)
    H, W = tex.shape[:2]
    out = np.empty(M.shape + (3,), np.float32); out[:] = bg
    c = np.stack([UV[M][:, 1] * H - 0.5, UV[M][:, 0] * W - 0.5])
    for i in range(3):
        out[..., i][M] = map_coordinates(tex[..., i], c, order=1, mode="nearest")
    ss = M.shape[0] // size
    return out.reshape(size, ss, size, ss, 3).mean((1, 3))


def crop(img, bg=(0.965, 0.955, 0.935), pad=14):
    d = np.abs(img - np.array(bg)).sum(-1) > 0.02
    y, x = np.where(d.any(1))[0], np.where(d.any(0))[0]
    return slice(max(y[0] - pad, 0), y[-1] + pad), slice(max(x[0] - pad, 0), x[-1] + pad)


def to_img(a):
    return Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))
