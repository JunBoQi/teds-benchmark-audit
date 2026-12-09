# -*- coding: utf-8 -*-
"""Minimal publication-style charting with Pillow (no matplotlib available)."""
import os
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = r"C:\Windows\Fonts"


def _font(size, bold=False):
    names = ["arialbd.ttf", "arial.ttf"] if bold else ["arial.ttf", "segoeui.ttf"]
    for n in names:
        p = os.path.join(FONT_DIR, n)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


SS = 3  # supersampling


class Canvas:
    def __init__(self, w, h, margin=(95, 70, 40, 70)):
        self.W, self.H = w * SS, h * SS
        self.img = Image.new("RGB", (self.W, self.H), "white")
        self.d = ImageDraw.Draw(self.img)
        l, t, r, b = [m * SS for m in margin]
        self.box = (l, t, self.W - r, self.H - b)

    def finish(self, path, w, h):
        self.img = self.img.resize((w, h), Image.LANCZOS)
        self.img.save(path, dpi=(300, 300))
        return path

    # ---------------------------------------------------------------- axes
    def axes(self, xlim, ylim, xticks, yticks, xlab, ylab, title=None,
             yfmt="{:.1f}", xfmt="{:.2f}", grid=True):
        d = self.d
        l, t, r, b = self.box
        (x0, x1), (y0, y1) = xlim, ylim

        if grid:
            for yv in yticks:
                py = b - (yv - y0) / (y1 - y0) * (b - t)
                d.line([l, py, r, py], fill=(232, 232, 232), width=SS)
        for yv in yticks:
            py = b - (yv - y0) / (y1 - y0) * (b - t)
            d.line([l - 6 * SS, py, l, py], fill="black", width=SS)
            d.text((l - 10 * SS, py), yfmt.format(yv), font=_font(11 * SS),
                   fill="black", anchor="rm")
        for xv in xticks:
            px = l + (xv - x0) / (x1 - x0) * (r - l)
            d.line([px, b, px, b + 6 * SS], fill="black", width=SS)
            d.text((px, b + 10 * SS), xfmt.format(xv), font=_font(11 * SS),
                   fill="black", anchor="mt")
        d.line([l, b, r, b], fill="black", width=2 * SS)
        d.line([l, t, l, b], fill="black", width=2 * SS)
        d.text(((l + r) / 2, b + 42 * SS), xlab, font=_font(13 * SS), fill="black", anchor="mt")
        self.rotated((l - 66 * SS, (t + b) / 2), ylab, _font(13 * SS), "black")
        if title:
            d.text(((l + r) / 2, 22 * SS), title, font=_font(14 * SS, True),
                   fill="black", anchor="mt")
        return l, t, r, b

    def rotated(self, xy, text, font, fill, angle=90):
        bbox = self.d.textbbox((0, 0), text, font=font)
        w, h = bbox[2] - bbox[0] + 6, bbox[3] - bbox[1] + 6
        tmp = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        ImageDraw.Draw(tmp).text((3, 3), text, font=font, fill=fill)
        tmp = tmp.rotate(angle, expand=True)
        self.img.paste(tmp, (int(xy[0] - tmp.width / 2), int(xy[1] - tmp.height / 2)), tmp)

    def X(self, v, xlim):
        l, t, r, b = self.box
        return l + (v - xlim[0]) / (xlim[1] - xlim[0]) * (r - l)

    def Y(self, v, ylim):
        l, t, r, b = self.box
        return b - (v - ylim[0]) / (ylim[1] - ylim[0]) * (b - t)

    # ---------------------------------------------------------------- series
    def line(self, xs, ys, xlim, ylim, color, width=2, dash=False, label=None):
        pts = [(self.X(x, xlim), self.Y(y, ylim)) for x, y in zip(xs, ys)]
        if dash:
            for i in range(len(pts) - 1):
                if i % 2 == 0:
                    self.d.line([pts[i], pts[i + 1]], fill=color, width=width * SS)
        else:
            self.d.line(pts, fill=color, width=width * SS, joint="curve")
        return pts

    def markers(self, xs, ys, xlim, ylim, color, r=3):
        for x, y in zip(xs, ys):
            px, py = self.X(x, xlim), self.Y(y, ylim)
            self.d.ellipse([px - r * SS, py - r * SS, px + r * SS, py + r * SS],
                           fill=color, outline="white")

    def vlines(self, xs, ylim, color=(220, 220, 220)):
        l, t, r, b = self.box
        for x in xs:
            px = self.X(x, (0, 1))
            self.d.line([px, t, px, b], fill=color, width=SS)

    def legend(self, items, pos="br"):
        d = self.d
        l, t, r, b = self.box
        pad = 10 * SS
        w = 150 * SS
        h = (16 * len(items) + 8) * SS
        if pos == "br":
            x0, y0 = r - w - pad, b - h - pad
        elif pos == "tr":
            x0, y0 = r - w - pad, t + pad
        else:
            x0, y0 = l + pad, t + pad
        d.rectangle([x0, y0, x0 + w, y0 + h], fill="white", outline=(200, 200, 200), width=SS)
        for i, (label, color, dashed) in enumerate(items):
            yy = y0 + (14 + i * 16) * SS
            if dashed:
                for k in range(0, 40, 8):
                    d.line([x0 + 8 * SS + k * SS, yy, x0 + 16 * SS + k * SS, yy],
                           fill=color, width=2 * SS)
            else:
                d.line([x0 + 8 * SS, yy, x0 + 38 * SS, yy], fill=color, width=2 * SS)
            d.text((x0 + 44 * SS, yy), label, font=_font(10 * SS), fill="black", anchor="lm")


def grouped_bars(path, groups, series, ylim, yticks, ylab, xlab, title=None,
                 colors=None, w=1000, h=520):
    """groups: list of x labels; series: list of (name, [mean...], [sd...])."""
    c = Canvas(w, h, margin=(80, 70, 40, 80))
    n_g = len(groups)
    n_s = len(series)
    c.axes((0, n_g), ylim, [], yticks, xlab, ylab, title, yfmt="{:.2f}")
    l, t, r, b = c.box
    slot = (r - l) / n_g
    bw = slot / (n_s + 1.4)
    colors = colors or ["#1F3A5F", "#C9A227", "#2E7D5B", "#8B5E9E", "#B3541E"]
    base = c.Y(ylim[0], ylim)
    for k, (name, means, sds) in enumerate(series):
        col = colors[k % len(colors)]
        for i, (m, s) in enumerate(zip(means, sds)):
            group_left = l + slot * i + (slot - n_s * bw) / 2
            cx = group_left + bw * (k + 0.5)
            y_mid = c.Y(m, ylim)
            c.d.rectangle([cx - bw * 0.42, y_mid, cx + bw * 0.42, base], fill=col)
            if s:
                y_hi = c.Y(m + s, ylim)
                y_lo = c.Y(m - s, ylim)
                c.d.line([cx, y_lo, cx, y_hi], fill="black", width=2 * SS)
                c.d.line([cx - bw * 0.22, y_hi, cx + bw * 0.22, y_hi], fill="black", width=2 * SS)
                c.d.line([cx - bw * 0.22, y_lo, cx + bw * 0.22, y_lo], fill="black", width=2 * SS)
    for i, g in enumerate(groups):
        c.d.text((l + slot * (i + 0.5), b + 12 * SS), g, font=_font(10 * SS),
                 fill="black", anchor="mt")
    c.legend([(s[0], colors[k % len(colors)], False) for k, s in enumerate(series)], "tr")
    return c.finish(path, w, h)
