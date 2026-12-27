"""Time-periodic motion, illumination, and hand-plotted cues for each engraving."""

from math import cos, pi, sin, tau
from zlib import crc32

import cv2 as cv
import numpy as np

# All cues use the 400-square print centred 890px down the 1100 x 1700 cover.
Y, X = np.indices((400, 400), dtype="f") + 0.5
V, U = np.indices((161, 161), dtype="f") * 2.5
R = np.hypot(X - 200, Y - 179)


def ease(a, b, z):
    v = np.clip((z - a) / (b - a), 0, 1)
    return v * v * (3 - 2 * v)


def oval(x, y, w, h):
    return np.exp(-(((X - x) / w) ** 2) - ((Y - y) / h) ** 2)


def zone(x, y, w, h, soft=0.45):
    return ease(1, 1 - soft, np.hypot((U - x) / w, (V - y) / h))


def crop(x, y, w, h):
    return np.s_[
        max(0, int(y - h)) : min(400, int(y + h) + 1), max(0, int(x - w)) : min(400, int(x + w) + 1)
    ]


def rotate(x, y, a):
    return x * np.cos(a) - y * np.sin(a), x * np.sin(a) + y * np.cos(a)


def smooth(a, sigma):
    return cv.GaussianBlur(a, (0, 0), sigma)


def polygon(vertices, feather=1):
    a = np.zeros_like(X)
    cv.fillPoly(a, [np.int32(vertices)], 1.0)
    return smooth(a, feather)


DISC = ease(157, 154, R)
GILT = np.exp(-(((R - 162.5) / 0.78) ** 2))

# Position of the reflected light on the gold foil for each composition.
SUN = {
    "meditations": (105, 91),
    "iliad": (256, 100),
    "odyssey": (273, 191),
    "aeneid": (69, 118),
    "nicomachean-ethics": (230, 101),
    "confessions": (210, 89),
    "genesis": (209, 92),
    "mark": (314, 88),
    "analects": (237, 112),
    "divine-comedy": (278, 98),
    "dhammapada": (222, 156),
    "golden-sayings": (267, 84),
    "gilgamesh": (233, 105),
    "tao-te-ching": (122, 108),
    "the-prince": (293, 177),
    "apology-crito-phaedo": (146, 64),
    "hamlet": (252, 102),
    "the-art-of-war": (247, 172),
    "bhagavad-gita": (176, 103),
}


class Stage:
    def __init__(self, slug, plate, paper, lib):
        self.action = getattr(self, slug.replace("-", "_"))
        self.project = lib.project
        self.paper = paper
        self.ink = plate
        # Premultiply before filtering transparent engraving edges.
        plate[:, :, :3] = np.rint(plate[:, :, :3] * (plate[:, :, 3:] / 255.0)).astype("uint8")
        self.output = np.empty_like(paper)
        self.mesh = np.empty((161, 161, 4), "f")
        self.alpha = cv.resize(plate[:, :, 3], (400, 400), interpolation=cv.INTER_AREA).astype("f") / 255
        self.tone = cv.resize(plate[:, :, 2], (400, 400), interpolation=cv.INTER_AREA).astype("f") / 255
        self.rand = np.random.default_rng(crc32(slug.encode())).random((250, 9))
        self.phase = tau * self.rand[-1, 0]
        x, y = SUN[slug]
        self.halo = oval(x, y, 56, 52)
        self.sunmask = oval(x, y, 115, 115)
        a = np.arctan2(Y - y, X - x)
        self.rays = [np.cos(13 * a), np.sin(13 * a), np.cos(27 * a), np.sin(27 * a)]
        self.hot = GILT * oval(x, y, 130, 130)
        self.cache = {}

    def draw(self, t):
        self.t = t
        p = self.p = t * pi / 8
        q = p + self.phase
        self.mesh[:, :, 0] = U
        self.mesh[:, :, 1] = V
        self.mesh[:, :, 2] = 0
        self.mesh[:, :, 3] = 1
        self.x, self.y, self.z, self.lit = [self.mesh[:, :, i] for i in range(4)]
        # Slow variations in the angle of the light, behind the engraved plate.
        tilt = 0.74 * sin(2 * q) + 0.23 * sin(3 * p + 0.8)
        a, b, c, d = self.rays
        rays = (
            0.47
            + 0.25 * (a * cos(tilt) + b * sin(tilt))
            + 0.16 * (c * cos(2 * tilt + p) + d * sin(2 * tilt + p))
        )
        self.sky = DISC * (
            self.halo * (18 + 8 * sin(2 * q)) + self.sunmask * rays * (18 + 8 * cos(3 * q))
        )
        self.sky += self.hot * (29 + 25 * cos(2 * q + 1.2))
        self.light = np.zeros_like(X)
        self.fine = np.zeros((800, 800), "f")
        self.far = np.zeros_like(self.fine)
        self.action(p)
        light = cv.resize(self.light, (800, 800), interpolation=cv.INTER_CUBIC) + self.fine
        sky = cv.resize(self.sky, (800, 800), interpolation=cv.INTER_CUBIC) + self.far
        if not (light.dtype == sky.dtype == np.float32):
            raise ValueError("Lighting buffers must be 32-bit floats")
        self.project(*(a.ctypes.data for a in (self.ink, self.paper, self.mesh, sky, light, self.output)))
        return self.output

    def flex(self, mask, dx, dy, depth=0, shine=0):
        self.x += mask * dx
        self.y += mask * dy
        self.z += mask * depth
        self.lit += mask * shine

    def turn(self, mask, x, y, angle, depth=0):
        dx, dy = rotate(U - x, V - y, angle)
        self.flex(mask, dx + x - U, dy + y - V, depth)

    def breeze(self, mask, x, y, amp, frequency=3, heading=0):
        # A pinned edge and staggered waves travelling out to a free edge.
        along, across = rotate(U - x, V - y, -heading)
        a = self.p * frequency - along * 0.043 + across * 0.023
        b = (frequency + 2) * self.p - 0.069 * along - 0.04 * across
        lift = np.sin(a) + 0.31 * np.sin(b)
        depth = np.cos(a + 0.4) + 0.35 * np.cos(b)
        dx, dy = rotate(-0.13 * lift - 0.19 * depth, lift, heading)
        self.flex(mask, amp * dx, amp * dy, amp * 1.62 * depth, 0.061 * depth)

    def glow(self, x, y, w, h, power, behind=False):
        sl = crop(x, y, 2.8 * w, 2.8 * h)
        a = self.sky if behind else self.light
        a[sl] += power * np.exp(-(((X[sl] - x) / w) ** 2) - ((Y[sl] - y) / h) ** 2)

    def flash(self, x, y, k, size=1):
        if k < 0.008:
            return
        self.glow(x, y, 6 * size, 5 * size, 39 * k)
        self.glow(x, y, 1.45 * size, 1.45 * size, 142 * k)
        for dx, dy in [(3.9, 0.38), (0.33, 4.9)]:
            self.glow(x, y, dx * size, dy * size, 66 * k)

    def sparkle(self, x, y, r, strength, behind=False):
        a = self.far if behind else self.fine
        x = x * 2 - 0.5
        y = y * 2 - 0.5
        w = int(5 * r) + 1
        u, v = int(x), int(y)
        if not (w < u < 799 - w and w < v < 799 - w):
            return
        grid = np.arange(-w, w + 1, dtype="f")
        d = ((grid + u - x) ** 2 + ((grid + v - y) ** 2)[:, None]) / (4 * r * r)
        a[v - w : v + w + 1, u - w : u + w + 1] += strength * (np.exp(-d) + 0.17 * np.exp(-d * 0.25))

    def motes(self, n, x, y, w, h, lift=53, drift=14, gain=1):
        for i, (u, v, r, s, phase, f, k, angle, b) in enumerate(self.rand[:n]):
            z = (phase + self.p / tau * (1 + int(s * 2))) % 1
            strength = (sin(pi * z) ** 2) * (0.62 + 0.38 * sin(self.p * (3 + int(4 * k)) + angle * tau))
            if strength < 0.05:
                continue
            px = x + (u - 0.5) * w + sin(self.p * (1 + int(3 * f)) + angle * tau) * 6 + (z - 0.5) * drift
            py = (
                y
                + (v - 0.5) * h
                - (z - 0.5) * lift * (0.72 + 0.41 * s)
                + sin(3 * self.p + phase * tau) * 3
            )
            self.sparkle(px, py, 0.3 + 0.66 * r, (74 + 72 * r) * strength * gain, behind=b > 0.36)

    def shape(self, vertices, amount, behind=False):
        # Antialiased signed light for very small moving ink silhouettes.
        a = self.far if behind else self.fine
        pts = np.asarray(vertices) * 2
        x, y = np.floor(np.min(pts, axis=0) - 2).astype(int)
        r, b = np.ceil(np.max(pts, axis=0) + 2).astype(int)
        if min(x, y) < 0 or max(r, b) > 800:
            return
        alpha = np.zeros((b - y, r - x), np.uint8)
        cv.fillPoly(alpha, [np.int32((pts - [x, y]) * 16)], 255, cv.LINE_AA, 4)
        a[y:b, x:r] += alpha * (float(amount) / 255)

    def bird(self, start, duration, a, b, height, scale, bank=1, phase=0):
        # A dip into a glide separates short runs of wing beats.
        u = (self.t - start) / duration
        if not 0 < u < 1:
            return
        x = a[0] + (b[0] - a[0]) * u + 4 * sin(tau * u)
        y = a[1] + (b[1] - a[1]) * u - height * sin(pi * u) + 1.7 * sin(11 * u + phase)
        roll = bank * (0.22 * cos(pi * u) + 0.12 * sin(8 * u + phase))
        beat = sin(tau * (2.18 * self.t + 0.1 * sin(4 * self.t)) + phase)
        active = ease(0.18, 0.52, abs(sin(2.3 * self.t + phase)))
        h = -4.7 + (5.8 * beat + 3.4) * active
        w = 10 - 2.6 * active * beat**2
        f = scale * (0.62 + 0.46 * sin(pi * u))
        path = [
            (-2.2, 0.2),
            (-0.9, -0.9),
            (-0.38 * w, h * 0.72 - 1.15),
            (-w, h - 0.63),
            (-w * 0.51, h * 0.63),
            (-0.7, 1.1),
            (0.2, 2.25),
            (1, 1.16),
            (0.55 * w, h * 0.48),
            (w + 0.8, h + 0.7),
            (0.43 * w, h * 0.57 - 1.54),
            (0.72, -0.95),
        ]
        points = [
            (x + f * (dx * cos(roll) - dy * sin(roll)), y + f * (dy * cos(roll) + dx * sin(roll)))
            for dx, dy in path
        ]
        self.shape(points, -145 * ease(0, 0.14, u) * ease(1, 0.83, u), True)

    def leaf(self, start, duration, src, dest, w, h, wind, phase=0, tone=-90, behind=False):
        u = (self.t - start) / duration
        if not 0 < u < 1:
            return
        a = tau * u + phase
        x = src[0] + (dest[0] - src[0]) * u + wind * sin(1.8 * a) * sin(pi * u)
        y = src[1] + (dest[1] - src[1]) * u + 4 * sin(4 * a)
        roll = 0.42 + 1.14 * sin(a * 1.8) + 0.35 * cos(4 * a)
        angle = cos(2.3 * a)
        sx = w * (0.91 + 0.09 * cos(3 * a))
        sy = h * (0.22 + 0.78 * abs(angle))
        mix = ease(0, 0.08, u) * ease(1, 0.81, u)
        for sign in [-1, 1]:
            side = [
                (-1.25, 0.04),
                (-0.67, -0.11),
                (-0.28, sign * 0.72 - 0.12),
                (0.28, sign * 0.78 - 0.13),
                (0.98, -0.28),
                (0.27, -0.1),
                (-0.68, 0.02),
            ]
            pts = [
                (x + sx * i * cos(roll) - sy * j * sin(roll), y + sx * i * sin(roll) + sy * j * cos(roll))
                for i, j in side
            ]
            self.shape(pts, mix * (tone + sign * 27 * angle), behind)

    def sheen(self, mask, x, y, angle, width, strength):
        d = ((X - x) * cos(angle) + (Y - y) * sin(angle)) / width
        self.light += mask * np.exp(-d * d) * strength

    def meditations(self, p):
        # A laurel outside the portrait casts a shifting shadow across the gilt sun.
        shade = np.zeros_like(X)
        for j in range(9):
            y = 76 + j * 21
            x = 95 - 27 * sin(j * 0.42) + 7 * sin(2 * p - 0.27 * j)
            a = -39 + 6 * cos(2 * p - 0.27 * j)
            cv.ellipse(shade, (round(x * 8), round(y * 8)), (185, 45), a, 0, 360, 1, -1, cv.LINE_AA, 3)
            cv.ellipse(
                shade,
                (round((x - 24) * 8), round((y - 6) * 8)),
                (145, 39),
                a + 97,
                0,
                360,
                1,
                -1,
                cv.LINE_AA,
                3,
            )
        self.sky -= smooth(shade, 6) * DISC * (19 + 7 * sin(p))
        self.sheen(oval(237, 133, 56, 87) * self.tone, 229 + 23 * sin(p), 135, 0.41, 21, 21)
        self.flex(zone(214, 309, 86, 54), 0, 0.94 * sin(4 * p), 1.6 * cos(4 * p), 0.034 * sin(4 * p))
        a = p * 2
        self.flash(113 + 9 * cos(a), 253 + 9 * sin(a), (0.5 + 0.5 * cos(a + 1.7)) ** 5)
        self.motes(30, 207, 171, 224, 116, 53, 6, 0.7)

    def iliad(self, p):
        self.breeze(zone(172, 77, 15, 25) * ease(50, 81, V), 185, 54, 2.3, 4, 2.15)
        self.breeze(zone(116, 280, 40, 94) * ease(157, 121, U), 151, 145, 3.1, 3, 1.8)
        shield = np.hypot((X - 237) / 41, (Y - 205) / 63)
        self.sheen(ease(1, 0.93, shield) * (0.48 + self.tone), 236 + 69 * sin(p), 200, 0.48, 9, 54)
        self.flash(143, 28, ((0.5 + 0.5 * cos(2 * p - 1.9)) ** 10), 1.38)
        self.flash(257, 154, ((0.5 + 0.5 * cos(2 * p - 0.72)) ** 10), 1.05)
        self.motes(39, 212, 259, 204, 100, 105, -44, 0.86)

    def odyssey(self, p):
        # The hull heels about its waterline. The sail catches a separate wind.
        boat = ease(232, 226, V) * ease(231, 235, U) * ease(316, 306, U) * ease(137, 157, V)
        self.turn(boat, 269, 227, 0.034 * sin(4 * p) + 0.015 * cos(7 * p))
        self.flex(boat, 1.7 * sin(3 * p), 1.03 * sin(5 * p) + 0.69 * cos(3 * p), 1.9 * sin(4 * p))
        self.breeze(zone(258, 195, 27, 20), 264, 173, 1.14, 4, 1.65)
        self.breeze(zone(77, 197, 60, 49) * ease(128, 72, U) * ease(237, 221, V), 149, 156, 3.7, 4, 2.86)
        self.glow(269, 235, 38, 4, 13 + 9 * cos(5 * p))
        # Irregular broken wavelets and the moving pool of reflected sunlight.
        self.surf(73, 267, 277, 233, 70, 34)
        self.surf(33, 69, 98, 237, 30, 13)
        # The six printed gulls bank together in the offshore breeze.
        flock = ease(248, 266, U) * ease(151, 122, V) * ease(10, 35, V)
        self.flex(flock, 5.3 * sin(p) + 1.8 * sin(3 * p), 3.5 * np.cos(2 * p + V * 0.028))
        for i, (x, y) in enumerate([(310, 41), (294, 59), (325, 67), (314, 91), (276, 105), (288, 118)]):
            bird = zone(x, y, 14, 10, 0.36)
            self.turn(bird, x, y, 0.19 * sin(3 * p + 1.9 * i))
            self.y += bird * np.abs(U - x) * 0.14 * sin((7 + i) * p + i)

    def surf(self, count, cx, cy, top, w, h):
        for i, (u, v, r, s, o, f, k, _, _) in enumerate(self.rand[-count:]):
            y = cy + (v - 0.5) * h + 1.25 * sin(6 * self.p + u * tau)
            x = cx + (u - 0.5) * w + 4 * sin(4 * self.p + v * tau)
            brightness = (0.5 + 0.5 * cos(self.p * (4 + int(s * 4)) + o * tau)) ** 4
            if y < top or brightness < 0.04:
                continue
            self.glow(x, y, 1.2 + 5.6 * r, 0.49 + 0.44 * k, brightness * (51 + 72 * f))

    def aeneid(self, p):
        self.breeze(zone(56, 272, 73, 45) * ease(116, 39, U), 135, 222, 3.4, 3, 2.8)
        self.breeze(zone(241, 278, 29, 37), 278, 230, 1.96, 4, 2.25)
        smoke = ease(77, 65, U) * ease(228, 158, V)
        self.flex(
            smoke,
            4.9 * np.sin(2 * p + 0.055 * V),
            2.9 * np.cos(3 * p + 0.065 * V),
            2.6 * sin(2 * p),
            0.087 * np.sin(2 * p + 0.123 * V),
        )
        flame = 0.58 * sin(13 * p) + 0.24 * sin(29 * p) + 0.18 * sin(41 * p)
        self.glow(45, 220, 19, 32, 36 + 19 * flame + 9 * cos(4 * p))
        for u, v, r, s, o, f, k, _, _ in self.rand[30:62]:
            a = (s + self.t / 16 * (2 + int(3 * f))) % 1
            x = 37 + u * 23 + 12 * a + 5 * sin(5 * p + o * tau)
            y = 228 - a * (65 + 62 * v)
            self.sparkle(x, y, 0.35 + r * 0.66, (sin(pi * a) ** 1.6) * (136 + 68 * k))
        self.sheen(oval(210, 161, 26, 40), 202 + 30 * cos(p), 160, -0.33, 6, 22)

    def nicomachean_ethics(self, p):
        branch = zone(217, 66, 72, 47) * ease(163, 245, U)
        self.breeze(branch, 160, 52, 2.5, 3)
        self.breeze(zone(200, 72, 34, 33), 158, 61, 1.45, 4)
        self.leaf(1.25, 9.5, (236, 67), (324, 264), 5.7, 2.24, 16, 1.4, -105, True)
        self.leaf(7.1, 7, (86, 87), (61, 258), 4.34, 2.1, 13, 0.6, -83, True)
        self.dapple(146, 197, 126, 153, p)
        self.motes(23, 186, 167, 229, 157, 32, 38, 0.77)

    def dapple(self, x, y, w, h, p):
        if "canopy" not in self.cache:
            noise = np.random.default_rng(33).normal(size=(31, 29)).astype("f")
            self.cache["canopy"] = cv.resize(noise, (400, 400), interpolation=cv.INTER_CUBIC)
            self.cache["pool"] = oval(x, y, w, h) * (0.24 + self.tone)
        n = self.cache["canopy"]
        dx = 6 * sin(2 * p) + 1.8 * cos(5 * p)
        dy = 5 * cos(3 * p) + 2 * sin(4 * p)
        shade = cv.warpAffine(
            n, np.float32([[1, 0, dx], [0, 1, dy]]), (400, 400), borderMode=cv.BORDER_REFLECT
        )
        self.light += self.cache["pool"] * (shade.clip(-1, 1) * 13 + 4)

    def confessions(self, p):
        # Augustine beneath the fig tree. The light falls along the open codex.
        self.breeze(zone(210, 40, 46, 32) * ease(167, 211, U), 167, 41, 2.6, 3, 0.1)
        self.breeze(zone(63, 66, 45, 45), 98, 44, 1.74, 4, 2.6)
        page = polygon(
            [
                (207, 245),
                (219, 222),
                (238, 196),
                (253, 192),
                (266, 195),
                (289, 183),
                (308, 184),
                (291, 218),
                (249, 236),
            ],
            1.3,
        )
        self.sheen(page, 260 + 36 * cos(p), 216, 0.45, 16, 36)
        self.flex(
            zone(290, 196, 25, 14) * ease(214, 189, V),
            0.48 * sin(3 * p),
            1.24 * sin(3 * p),
            1.4 * cos(3 * p),
        )
        beam = oval(225, 133, 81, 125)
        self.sheen(beam, 225 + 12 * sin(2 * p), 134, -0.44, 16, 15 + 7 * sin(3 * p))
        self.glow(166, 95, 21, 27, 7 + 5 * sin(2 * p))
        self.motes(52, 230, 132, 94, 124, 62, -26, 0.88)

    def genesis(self, p):
        # Shallow wing strokes hinged at the shoulders. Primary feathers lag the bones.
        for sign, x, y in [(-1, 167, 187), (1, 224, 185)]:
            reach = (U - x) * sign
            root = (
                ease(-5, 64, reach) * ease(243, 182, V)
                if sign == -1
                else ease(-5, 50, reach) * ease(203, 160, V)
            )
            if sign > 0:
                root *= 1 - zone(252, 185, 31, 30, 0.37)
            theta = 3 * p - 0.005 * reach + sign * 0.11
            angle = sign * (0.041 * np.sin(theta) + 0.009 * np.sin(5 * p - 0.014 * reach))
            self.turn(root, x, y, angle, reach * 0.072 * np.cos(theta))
            self.lit += root * (0.045 * np.cos(theta))
            self.breeze(root * ease(71, 145, reach), x, y, 1.16, 5, pi if sign < 0 else 0)
        tail = zone(99, 269, 78, 62) * ease(160, 85, U)
        self.turn(tail, 145, 239, 0.043 * sin(3 * p + 0.84))
        twig = zone(302, 213, 40, 40) * ease(275, 297, U)
        self.turn(twig, 275, 201, 0.083 * sin(4 * p) + 0.038 * cos(7 * p))
        self.surf(68, 201, 365, 353, 240, 22)
        self.glow(227, 181, 43, 29, 9 + 6 * sin(3 * p))
        self.motes(20, 192, 115, 142, 95, 48, -10, 0.69)

    def mark(self, p):
        sail = (
            ease(91, 68, U + 0.21 * (69 - V))
            * ease(72, 109, V)
            * ease(211, 183, V)
            * (1 - zone(82, 204, 44, 35, 0.5))
        )
        self.breeze(sail, 91, 88, 4.3, 4, 2.95)
        self.breeze(zone(269, 145, 36, 56), 233, 84, 1.25, 4, 1.24)
        water = ease(276, 324, V) * ease(368, 345, V)
        wave = 0.079 * U + 0.107 * V
        self.flex(
            water,
            1.76 * np.cos(5 * p + wave),
            1.66 * np.sin(4 * p + wave),
            1.8 * np.sin(5 * p + wave),
            0.06 * np.cos(5 * p + wave),
        )
        # A fine curling lip breaks and throws short arcs of spray across the bow.
        for w, v, r, s, o, f, k, b, a in self.rand[:99]:
            u = (s + self.t / 16 * (4 + int(4 * f))) % 1
            x = 235 + (w - 0.5) * 56 - 18 * u * (1 + k)
            y = 276 + (235 - x - 18 * u * (1 + k)) ** 2 * 0.015 + v * 9 - (11 + 15 * a) * 4 * u * (1 - u)
            self.sparkle(x, y, 0.42 + 0.45 * r, (sin(pi * u) ** 2) * (75 + 75 * b))
        self.sheen(oval(296, 98, 55, 98), 306 + 19 * sin(p), 98, 0.56, 24, 12 + 9 * sin(2 * p))
        self.glow(235, 293, 63, 23, 14 + 10 * sin(5 * p))

    def analects(self, p):
        # The stalk bends from the base, with more give at its tip.
        bamboo = ease(175, 46, V) * ease(120, 76, U) + zone(112, 30, 34, 16) * 0.69
        bamboo *= ease(48, 31, V) + ease(31, 48, V) * ease(101, 76, U)
        self.turn(bamboo, 34, 162, 0.029 * sin(3 * p) + 0.009 * sin(5 * p + 0.6))
        self.breeze(zone(53, 96, 58, 52) * ease(78, 62, U), 34, 124, 1.52, 5, 0.4)
        self.breeze(zone(340, 198, 18, 36) * ease(169, 203, V), 329, 160, 1.92, 4, 1.25)
        self.leaf(0.8, 7.5, (122, 38), (254, 185), 7, 1.44, 19, 0.34, -96, True)
        self.leaf(6.5, 8.25, (74, 81), (46, 224), 6, 1.25, 14, 2, -90, True)
        self.sheen(oval(185, 255, 75, 11) * self.tone, 180 + 100 * sin(p), 255, 0.37, 13, 32)
        self.motes(23, 205, 148, 169, 95, 42, 21, 0.6)

    def mist(self, x, y, w, h, p, k=1):
        # Multiple banks of mist at successively greater depths.
        for i, (u, v, r, s, o, f, _, _, _) in enumerate(self.rand[90:114]):
            z = (u + p / tau * (1 + int(2 * s))) % 1
            self.glow(
                x + (z - 0.5) * w,
                y + h * (v - 0.5) + 3 * sin(2 * p + tau * o),
                12 + 23 * r,
                3.5 + 6 * f,
                (sin(z * pi) ** 2) * k * (9 + 6 * s),
            )

    def divine_comedy(self, p):
        self.breeze(zone(58, 232, 88, 115) * ease(151, 41, U), 154, 114, 3.1, 3, 2.5)
        self.mist(282, 258, 221, 95, p, 1.26)
        self.mist(298, 194, 138, 75, p, 0.73)
        cloud = zone(268, 263, 94, 56) * ease(216, 268, V)
        self.flex(
            cloud,
            2.84 * np.sin(p + 0.075 * V),
            1.5 * np.sin(2 * p + 0.051 * U),
            1.8 * sin(2 * p),
            0.029 * sin(3 * p),
        )
        # The stars that close each canticle appear just above the summit.
        for x, y, t, s in [
            (183, 83, 0, 0.52),
            (210, 59, 0.56, 0.79),
            (240, 78, 1.2, 0.54),
            (263, 66, 1.83, 0.78),
            (279, 86, 2.4, 0.49),
        ]:
            self.flash(x, y, (0.5 + 0.5 * cos(p - t - 1.12)) ** 5, s)
        self.glow(314, 118, 29, 19, 10 + 9 * cos(p - 3.7))

    def dhammapada(self, p):
        self.breeze(zone(255, 67, 69, 61) * ease(181, 264, U), 144, 53, 2.8, 3)
        self.dapple(131, 203, 102, 162, p)
        # Perspective flattens the widening water rings at the lotus.
        pool = oval(303, 338, 62, 16)
        radius = np.hypot(X - 312, (Y - 333) * 3.81)
        for i in range(2):
            t = (3 * p / tau + i * 0.5) % 1
            d = radius - 12 - 53 * t
            self.light += (
                pool
                * (np.exp(-((d / 2.4) ** 2)) * 64 - np.exp(-(((d - 3.6) / 2.4) ** 2)) * 28)
                * sin(pi * t)
            )
        self.glow(312, 321, 12, 11, 12 + 11 * sin(3 * p))
        self.leaf(2, 10, (253, 66), (266, 232), 5.2, 3.73, 23, 1.4, -83, True)
        self.motes(20, 250, 218, 184, 173, 49, 13, 0.99)

    def golden_sayings(self, p):
        # A swallow passes above the upturned hand and a reflection runs off the broken iron.
        self.bird(1.1, 5.8, (310, 84), (166, 35), 24, 0.68, 1, 0.6)
        iron = oval(223, 358, 41, 10) * self.alpha
        self.sheen(iron, 219 + 59 * sin(p - 0.9), 352, 0.38, 6, 66)
        self.flash(214, 357, (0.5 + 0.5 * cos(2 * p - 1.62)) ** 10, 0.74)
        self.glow(291, 107, 24, 12, 10 + 9 * cos(2 * p - 2.27))
        self.sheen(oval(350, 163, 18, 166), 352 + 13 * sin(p), 155, -0.08, 4, 22)
        self.breeze(zone(226, 286, 42, 32), 258, 208, 1.43, 3, 1.7)
        self.motes(25, 272, 171, 83, 157, 58, -24, 0.88)

    def gilgamesh(self, p):
        self.breeze(zone(300, 55, 93, 53) * ease(191, 299, U), 202, 46, 3.1, 3, 0.13)
        self.breeze(zone(109, 39, 84, 28), 60, 74, 1.1, 4, -0.22)
        self.dapple(183, 173, 120, 148, p)
        self.sheen(oval(102, 273, 17, 26), 109 + 24 * cos(2 * p), 270, 0.49, 6, 42)
        self.flash(102, 285, (0.5 + 0.5 * cos(2 * p - 1.6)) ** 8, 0.68)
        # Twisting cedar needles loosen from the lit end of the bough.
        for i in range(6):
            x = 257 + 67 * self.rand[i, 2]
            self.leaf(
                0.45 + i * 1.53,
                5.9,
                (x, 70),
                (x + 39 - 7 * i, 222 + i * 15),
                3.42,
                0.82,
                21,
                i * 0.8,
                -92,
                True,
            )
        self.motes(26, 171, 165, 205, 163, -56, 11, 0.82)

    def tao_te_ching(self, p):
        self.breeze(zone(294, 164, 46, 23) * ease(248, 304, U), 247, 153, 3.8, 3, 0.1)
        self.breeze(zone(249, 78, 33, 22) * ease(222, 251, U), 222, 61, 2.6, 4, 0.32)
        self.turn(zone(316, 249, 28, 43) * ease(214, 257, V), 299, 213, 0.075 * sin(2 * p))
        self.mist(332, 221, 97, 55, p, 0.82)
        self.bird(3, 6, (74, 143), (166, 66), 25, 0.54, -1)
        self.bird(3.8, 6, (61, 131), (162, 52), 18, 0.43, -1, 1.8)
        self.motes(20, 175, 239, 249, 137, 19, 64, 0.67)

    def the_prince(self, p):
        # Evening over Florence. A few lit windows below the Duomo.
        dusk = 0.5 - 0.5 * cos(p)
        self.light -= oval(298, 247, 88, 57) * dusk * 17
        self.sky -= DISC * dusk * 15
        self.sheen(oval(124, 250, 106, 104) * self.tone, 110 + 90 * cos(p), 238, 0.67, 22, 19)
        self.breeze(zone(55, 265, 79, 110) * ease(128, 38, U), 120, 132, 1.7, 2, 1.93)
        for i, (x, y) in enumerate(
            [
                (285.5, 282.6),
                (299.7, 282.6),
                (314, 274),
                (276, 250.5),
                (308, 274),
                (335, 304),
                (300, 222),
                (295, 210),
                (322, 232),
            ]
        ):
            strength = ease(0.18 + 0.046 * i, 0.33 + 0.046 * i, dusk) * (
                0.89 + 0.11 * sin((11 + i) * p + i)
            )
            self.glow(x, y, 1.22, 2.25, 115 * strength)
            self.glow(x, y, 3.25, 3.7, 23 * strength)
        for i, (x, y, dy) in enumerate([(335, 172, 0), (342, 183, 9), (319, 178, 18), (340, 176, -6)]):
            self.bird(
                1.4 + i * 0.64,
                6.35 - i * 0.27,
                (x, y),
                (151, 92 + dy),
                32 + i * 4,
                0.51 - 0.044 * i,
                1,
                i * 2,
            )

    def apology_crito_phaedo(self, p):
        # Light follows Socrates' gesture up from the cup.
        self.glow(340, 258, 15, 7, 11 + 10 * cos(2 * p))
        self.sheen(oval(342, 263, 15, 9), 342 + 15 * sin(2 * p), 262, -0.06, 2.85, 57)
        self.flash(350, 256, (0.5 + 0.5 * cos(2 * p - 0.69)) ** 11, 0.86)
        self.breeze(zone(222, 312, 72, 49), 194, 221, 1.02, 3, 1.2)
        self.sheen(oval(134, 129, 93, 113), 133 + 21 * cos(p), 98, 0.27, 18, 19 + 9 * sin(2 * p))
        self.glow(117, 44, 22, 28, 9 + 8 * sin(2 * p))
        self.motes(44, 127, 113, 108, 109, 89, 23, 0.86)
        self.motes(13, 311, 239, 73, 61, 37, -9, 0.6)

    def hamlet(self, p):
        self.breeze(zone(75, 104, 39, 55) * ease(112, 76, U), 117, 95, 1.6, 4, pi)
        self.breeze(zone(332, 314, 53, 23) * ease(340, 300, V), 309, 346, 2.45, 4, -1.03)
        self.sheen(oval(318, 112, 42, 27) * self.tone, 316 + 53 * sin(p), 111, -0.37, 19, 27)
        self.glow(297, 110, 6.1, 7.9, -8 - 7 * sin(2 * p))
        self.surf(17, 317, 297, 292, 60, 8)
        # A barred black feather turns and descends between Hamlet and Yorick.
        u = (self.t - 2.7) / 9.75
        if 0 < u < 1:
            x = 230 + 16 * sin(4 * pi * u + 0.7) + 4 * sin(13 * pi * u)
            y = 49 + 177 * u + 4 * sin(9 * pi * u)
            roll = 1.32 * sin(4 * pi * u) - 0.5
            breadth = 0.16 + 0.84 * abs(cos(5 * pi * u + 0.4))
            alpha = sin(pi * u) ** 0.66

            def local(i, j):
                return (x + i * cos(roll) - j * sin(roll), y + i * sin(roll) + j * cos(roll))

            self.shape(
                [local(-10, 0.94), local(-2, -0.48), local(6, -0.1), local(-2, 0.12)], -109 * alpha, True
            )
            for side in [-1, 1]:
                points = [
                    (-6, 0.1),
                    (-4, -0.4 + side * breadth * 1.85),
                    (-1, -0.4 + side * breadth * 2.36),
                    (-1.5, -0.4 + side * breadth * 0.88),
                    (0.2, -0.36 + side * breadth * 2.28),
                    (3, 0.1 + side * breadth * 2),
                    (8, 0.7),
                    (4, 0.1),
                    (-3, -0.3),
                ]
                self.shape([local(*point) for point in points], -(102 + 24 * side) * alpha, True)

    def the_art_of_war(self, p):
        # Banner fixed to the staff. A travelling ridge and the free tail respond
        # to the same gust as the two smaller standards down in the pass.
        edge = 93 + 25 * ease(140, 93, V)
        cloth = ease(42, 82, U) * ease(edge, edge - 17, U) * ease(57, 104, V) * ease(177, 146, V)
        self.breeze(cloth, 42, 72, 3.69, 4, 0.29)
        self.breeze(zone(63, 188, 27, 20) * ease(43, 67, U) * ease(84, 73, U), 41, 165, 4.75, 4, 0.33)
        self.breeze(zone(52, 254, 38, 36) * ease(91, 50, U), 112, 204, 2.63, 4, 2.82)
        self.breeze(zone(107, 75, 24, 16) * ease(129, 108, U) * ease(92, 80, V), 136, 57, 2.65, 4, 2.88)
        for x, y in [(242, 300), (337, 292)]:
            self.breeze(zone(x, y, 9, 8) * ease(x - 5, x + 3, U), x - 5, y, 0.92, 5, 0.1)
        self.mist(277, 278, 125, 65, p, 0.77)
        self.motes(33, 274, 283, 121, 46, 34, -31, 0.6)
        self.flash(47, 34, ((0.5 + 0.5 * cos(2 * p - 2.5)) ** 10), 0.86)

    def bhagavad_gita(self, p):
        # Peacock plume, glancing light along the wheel, petals over Arjuna.
        plume = zone(286, 37, 22, 23) * ease(53, 35, V)
        self.turn(plume, 270, 51, 0.091 * sin(3 * p) + 0.034 * cos(5 * p), 1.9 * sin(3 * p))
        self.breeze(zone(66, 175, 12, 18), 77, 151, 1.54, 4, 2.15)
        self.flash(259, 127, (0.5 + 0.5 * cos(2 * p - 1.5)) ** 9, 0.78)
        self.flash(280, 40, (0.5 + 0.5 * cos(2 * p - 0.56)) ** 6, 0.55)
        dx = X - 332
        dy = Y - 354
        rim = ease(98, 86, np.hypot(dx, dy)) * ease(385, 360, Y) * ease(386, 363, X)
        beam = -2.25 + 0.89 * sin(p - 0.7)
        self.light += (
            rim * (0.5 + self.tone) * np.exp(-(((dy * cos(beam) - dx * sin(beam)) / 10) ** 2)) * 39
        )
        self.glow(178, 121, 22, 22, 10 + 7 * sin(2 * p))
        self.motes(33, 174, 135, 93, 134, 46, 18, 0.95)
        for i in range(3):
            self.leaf(
                1.05 + 3 * i,
                7.5,
                (122 + i * 37, 60),
                (144 + i * 17, 209 + 16 * i),
                3.36,
                2.12,
                22,
                i * 1.42,
                66,
                True,
            )
