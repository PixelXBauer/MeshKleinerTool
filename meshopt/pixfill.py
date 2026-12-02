"""Nachbearbeitung gebackener Bilder -- reines numpy, ohne bpy (separat testbar).

Zwei Fehlerquellen fuer "Pixelschnee" werden hier behandelt:

1) Fehltreffer: findet ein Bake-Strahl innerhalb von max_ray_distance keine
   High-Poly-Flaeche, schreibt Cycles fuer dieses Texel 0 (schwarz). Der Bake-
   Margin fuellt nur AUSSERHALB der UV-Inseln -- Loecher IN der Insel bleiben
   schwarz (bei Normal-Maps sogar (0,0,0) = Normale (-1,-1,-1)).
2) Hintergrund/Mipmaps: alles ausserhalb der Inseln ist schwarz. Engines (Godot)
   erzeugen Mipmaps; bei kleinen Inseln und wenig Padding mischt schon die
   2.-3. Mip-Stufe Schwarz in die Insel -> dunkle Kanten/Flimmern bei Distanz.
   Dazu kommen JPEG-Blockartefakte an harten Insel/Schwarz-Kanten.

Loesung: Bild vor dem Bake mit einer Sentinel-Farbe fuellen, nach dem Bake
Sentinel-Pixel (= nicht beschrieben) und vereinzelte Null-Pixel (= Fehltreffer)
als Loecher markieren und iterativ mit dem Mittel gueltiger Nachbarn fuellen
(Dilation bis zum Bildrand = "unendliches" Padding).
"""
import numpy as np

SENTINEL = (1.0, 0.0, 1.0)          # Magenta: in 8 Bit exakt darstellbar
_N8 = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))


def shift(a: np.ndarray, dy: int, dx: int) -> np.ndarray:
    """out[y, x] = a[y + dy, x + dx]; ausserhalb des Bildes 0 (kein Wrap-around)."""
    out = np.zeros_like(a)
    h, w = a.shape[:2]
    out[max(-dy, 0):h - max(dy, 0), max(-dx, 0):w - max(dx, 0)] = \
        a[max(dy, 0):h - max(-dy, 0), max(dx, 0):w - max(-dx, 0)]
    return out


def sentinel_mask(px: np.ndarray, sentinel=SENTINEL, tol: float = 2e-3) -> np.ndarray:
    """True, wo das Pixel (noch) die Sentinel-Farbe hat (= vom Bake nicht beschrieben)."""
    return np.all(np.abs(px[..., :3] - np.asarray(sentinel, px.dtype)) < tol, axis=-1)


def miss_mask(px: np.ndarray, written: np.ndarray, normal_map: bool = False,
              min_valid_neighbors: int = 5) -> np.ndarray:
    """Fehltreffer innerhalb der UV-Inseln (exakt (0,0,0)).

    normal_map: (0,0,0) ist nie eine gueltige Tangent-Normale -> immer Loch.
    Farbe: echte schwarze Flaechen gibt es. Deshalb nur VEREINZELTE Null-Pixel
    (mindestens `min_valid_neighbors` der 8 Nachbarn sind gueltig und nicht 0)
    als Fehltreffer werten -- genau das Muster von "Schnee".
    """
    zero = np.all(px[..., :3] <= 0.0, axis=-1) & written
    if normal_map:
        return zero
    good = (written & ~zero).astype(np.int32)
    cnt = np.zeros(good.shape, np.int32)
    for dy, dx in _N8:
        cnt += shift(good, dy, dx)
    return zero & (cnt >= min_valid_neighbors)


def dilate_fill(px: np.ndarray, holes: np.ndarray, max_iter: int = 64) -> np.ndarray:
    """Loecher iterativ mit dem Mittel gueltiger 8er-Nachbarn fuellen.

    Nach max_iter Ringen wird der Rest mit dem Mittelwert aller gueltigen Pixel
    gefuellt (betrifft nur weit entfernten Hintergrund -> nur kleinste Mips).
    """
    px = px.astype(np.float32, copy=True)
    valid = ~holes
    if not valid.any():
        px[...] = (0.5, 0.5, 0.5, 1.0)[: px.shape[-1]]
        return px
    for _ in range(max_iter):
        if valid.all():
            break
        v = valid.astype(np.float32)
        pv = px * v[..., None]
        acc = np.zeros_like(px)
        cnt = np.zeros(valid.shape, np.float32)
        for dy, dx in _N8:
            acc += shift(pv, dy, dx)
            cnt += shift(v, dy, dx)
        new = (~valid) & (cnt > 0)
        if not new.any():
            break
        px[new] = acc[new] / cnt[new][:, None]
        valid = valid | new
    if not valid.all():
        px[~valid] = px[valid].mean(axis=0)
    return px


def fill_bake(px: np.ndarray, normal_map: bool = False, max_iter: int = 64):
    """Gebackenes Bild (H, W, 4) reparieren. Rueckgabe: (Bild, Statistik)."""
    written = ~sentinel_mask(px)
    misses = miss_mask(px, written, normal_map)
    out = dilate_fill(px, (~written) | misses, max_iter)
    if out.shape[-1] == 4:
        out[..., 3] = 1.0
    stats = dict(coverage=round(float(written.mean()), 4), miss_px=int(misses.sum()),
                 miss_ratio=round(float(misses.sum()) / max(1, int(written.sum())), 5))
    return out, stats
