"""Timeline JSON -> 9:16 MP4. Claude writes the timeline; this file does the motion, captions, audio and export."""
import json, math, os, random, re, subprocess, time
from PIL import Image, ImageDraw, ImageFilter, ImageChops
import motion as M
import fx as F
import studio as S
from util import (SR, ffmpeg, video_args, AUDIO_ARGS, probe_video, media_duration, hex_rgb, safe_name,
                  default_out_dir, log)
import audio as A

ENTER_KINDS = ("pop", "up", "down", "left", "right", "fade", "zoom", "type", "none")


# ---------------- timeline loading ----------------
class Timeline:
    def __init__(self, data, base_dir=None):
        if isinstance(data, str):
            base_dir = base_dir or os.path.dirname(os.path.abspath(data))
            with open(data, encoding="utf-8") as f:
                data = json.load(f)
        self.d = data
        self.base = base_dir or os.getcwd()
        self.W = int(data.get("width", 1080)); self.H = int(data.get("height", 1920)); self.fps = int(data.get("fps", 30))
        b = data.get("brand", {})
        self.accent = hex_rgb(b.get("accent", "#FFD84D"))   # neutral fallback; real colors come from the buyer's brand profile
        self.bg = hex_rgb(b.get("background", "#0E0E10"))
        self.text = hex_rgb(b.get("text", "#FFFFFF"))
        self.dark = hex_rgb(b.get("dark", "#161616"))
        self.logo = self.path(b.get("logo")) if b.get("logo") else None
        self.watermark = b.get("watermark", bool(self.logo))
        self.voice = self.path(data.get("voice")) if data.get("voice") else None
        w = data.get("words")
        if isinstance(w, str):
            with open(self.path(w), encoding="utf-8") as f:
                w = json.load(f)
        self.words = [dict(x) for x in (w or [])]
        for k in range(1, len(self.words)):
            if self.words[k]["w"].startswith(("-", "'")) and self.words[k - 1]["w"]:
                self.words[k - 1]["w"] += self.words[k]["w"]; self.words[k]["w"] = ""
        cap = data.get("captions", {})
        self.cap_on = cap.get("enabled", bool(self.words))
        self.cap_y = int(cap.get("y", 1440)); self.cap_max = int(cap.get("max_words", 3))
        self.cap_upper = cap.get("uppercase", True)
        self.music = data.get("music", "auto")
        if isinstance(self.music, str) and self.music not in ("auto", "none") and not self.music.startswith("auto:"):
            self.music = self.path(self.music)
        self.sfx = data.get("sfx", "auto")
        self.style = data.get("style", "studio")  # "studio" = approved house look; "live" = older blob look
        self.light = hex_rgb(b.get("light", "#FBF5F3")); self.ink = hex_rgb(b.get("ink", "#121012"))
        self.energy = data.get("energy", "high")  # "high" = dopamine mode (living background, beat pulse, glitch/whip cuts)
        self.scenes = []
        for i, s in enumerate(data.get("scenes", [])):
            self.scenes.append(self._scene(i, s))
        if not self.scenes:
            raise ValueError("timeline has no scenes")
        voice_d = media_duration(self.voice) if self.voice else 0
        self.duration = float(data.get("duration") or max(self.scenes[-1]["end"], voice_d + 0.6))
        self.warnings = []

    def path(self, p):
        if not p:
            return None
        p = os.path.expanduser(p)
        return p if os.path.isabs(p) else os.path.join(self.base, p)

    def t(self, v, default=None):
        """time: seconds, or {"word": i} (start of word i), {"word_end": i}, optional "offset" """
        if v is None:
            return default
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, dict):
            off = float(v.get("offset", 0))
            if "word" in v:
                return self.words[int(v["word"])]["start"] + off
            if "word_end" in v:
                return self.words[int(v["word_end"])]["end"] + off
        if isinstance(v, str):
            m = re.fullmatch(r"\s*@?(\d+)\s*", v)
            if m and self.words:
                return self.words[int(m.group(1))]["start"]
            return float(v)
        raise ValueError(f"bad time value: {v!r}")

    def _scene(self, i, s):
        start = self.t(s.get("start"), 0.0); end = self.t(s.get("end"))
        if end is None or end <= start:
            raise ValueError(f"scene {i}: end must be after start")
        layers, seen_at = [], {}
        for j, L in enumerate(s.get("layers", [])):
            L = dict(L)
            pinned = isinstance(L.get("at"), dict) or isinstance(L.get("at"), str)
            at = self.t(L.get("at"), start)
            hook = i == 0 and at <= start + 1e-3 and not L.get("hidden_at_start")
            if not pinned and not hook:  # children after parent: stagger layers that share a start time
                k = seen_at.get(round(at, 3), 0); seen_at[round(at, 3)] = k + 1
                at += k * M.STAGGER
            if hook:
                at = start - enter_duration(L) * 0.55  # hook: frame 0 already shows it, mid-motion
                L["_hook"] = True
            L["_at"] = at; L["_pinned"] = pinned
            L["_until"] = self.t(L.get("until"), end)
            L["_scene"] = i
            layers.append(L)
        auto = ["whip", "glitch", "punch"][i % 3] if self.d.get("energy", "high") == "high" else "punch"
        if self.d.get("style", "studio") == "studio":
            auto = "slash"
        if any(L.get("key") for L in layers) and i > 0:
            auto = "flash"
        for L in layers:  # screen keyframes and marks/taps resolved to seconds
            if L.get("type") == "screen":
                L["_scroll"] = sorted((self.t(k.get("at"), start), float(k.get("y", 0))) for k in L.get("scroll", [{"at": start, "y": 0}]))
                L["_marks"] = [dict(m, _at=self.t(m.get("at"), start), _until=self.t(m.get("until"), end)) for m in L.get("marks", [])]
                L["_taps"] = sorted([dict(tp, _at=self.t(tp.get("at"), start)) for tp in L.get("taps", [])], key=lambda x: x["_at"])
            if L.get("type") == "words":
                L["_from"] = int(L["from"]["word"] if isinstance(L.get("from"), dict) else L.get("from", 0))
                L["_to"] = int(L["to"]["word"] if isinstance(L.get("to"), dict) else L.get("to", len(self.words) - 1))
        bg = s.get("bg", {"type": "brand"})
        if isinstance(bg, str):
            bg = {"type": "studio", "mode": bg}
        mode = s.get("mode") or (bg.get("mode") if bg.get("type") == "studio" else None)
        if mode is None:
            mode = "accent" if bg.get("type") == "color" and hex_rgb(bg.get("color", "#000000")) == self.accent else "dark"
        if mode == "red":
            mode = "accent"
        return {"i": i, "start": start, "end": end, "bg": bg, "mode": mode, "chip": s.get("chip"),
                "layers": layers, "punch": s.get("punch", True), "sfx": s.get("sfx"),
                "confetti": self.t(s.get("confetti"), None) if s.get("confetti") is not None else None,
                "transition": s.get("transition", auto)}


# ---------------- per-layer motion ----------------
def enter_duration(L):
    t = L.get("type")
    if "dur" in L and t != "counter":
        return float(L["dur"])
    return M.DUR_SMALL if t in ("text", "tag", "label", "icon", "badge", "words") else M.DUR_MID


def transform(L, t, scene_end):
    """-> (visible, dx, dy, scale, alpha, chars_frac)"""
    at, until = L["_at"], L["_until"]
    if t < at or t >= until:
        return (False, 0, 0, 1, 0, 1)
    kind = L.get("enter", "pop" if L.get("type") in ("tag", "counter", "card", "icon", "badge") else ("fade" if L.get("type") == "words" else "up"))
    d = enter_duration(L)
    p = M.clamp01((t - at) / d)
    e = M.ENTER(p)
    dx = dy = 0.0; s = 1.0; a = 1.0; chars = 1.0
    if kind == "pop":
        s = 0.62 + 0.38 * M.settle(p); a = M.clamp01(p / 0.45)
    elif kind in ("up", "down"):
        dy = (90 if kind == "up" else -90) * (1 - e); a = M.clamp01(p / 0.5)
    elif kind in ("left", "right"):
        dx = (-140 if kind == "left" else 140) * (1 - e); dy = -28 * math.sin(math.pi * e)  # travel on an arc
        a = M.clamp01(p / 0.5)
    elif kind == "zoom":
        s = 1.25 - 0.25 * e; a = M.clamp01(p / 0.5)
    elif kind == "fade":
        a = e
    elif kind == "type":
        n = max(1, len(str(L.get("text", ""))))
        td = min(1.0, 0.035 * n)
        chars = M.clamp01((t - at) / td)
    if L.get("key"):  # the one exaggerated moment: enters 18% bigger and settles
        kp = M.clamp01((t - at) / 0.45)
        s *= 1 + 0.18 * (1 - M.ENTER(kp))
    z = L.get("zoom")
    if z and L.get("type") == "image":  # slow push while on screen
        span = max(0.01, until - at)
        s *= M.lerp(float(z[0]), float(z[1]), M.IN_OUT(M.clamp01((t - at) / span)))
    if until < scene_end - 1e-3 and t > until - M.EXIT:  # mid-scene exit: anticipation, then ease-in out
        q = M.clamp01((t - (until - M.EXIT)) / M.EXIT)
        if q < 0.3:
            dy += M.ANTICIP_PX * M.ENTER(q / 0.3)
        else:
            dy += M.ANTICIP_PX - 120 * M.EXIT_IN((q - 0.3) / 0.7)
        a *= 1 - M.EXIT_IN(q)
    if L.get("float", True) and t - at > d and L.get("type") not in ("words",):  # things keep breathing
        dy += 5 * math.sin(2 * math.pi * 0.45 * (t - at) + (int(float(L.get("y", 0))) % 7))
    return (True, dx, dy, s, a, chars)


def curve_check(L, scene_end, fps):
    """samples the enter motion; flags a step start (linear) or a hard stop"""
    at = L["_at"]; d = enter_duration(L)
    n = max(3, int(d * fps * 4))
    vals = []
    for k in range(n + 1):
        vis, dx, dy, s, a, _ = transform(dict(L, float=False), at + d * k / n, scene_end)
        vals.append((dx, dy, s * 400, a * 100))
    sp = [math.dist(vals[k], vals[k + 1]) for k in range(n)]
    peak = max(sp) or 1
    return sp[0] <= 0.6 * peak and sp[-1] <= 0.2 * peak


# ---------------- sprites ----------------
class Renderer:
    def __init__(self, tl: Timeline):
        self.tl = tl; self.W, self.H = tl.W, tl.H
        self.sprites = {}; self.bg_cache = {}; self.img_cache = {}
        self.vignette = M.vignette_layer(self.W, self.H)
        self.brand_bg = M.brand_background(self.W, self.H, tl.bg, tl.accent)
        self.wm = self._watermark() if tl.watermark and tl.logo else None
        self.cap_groups = self._caption_groups() if tl.cap_on and tl.words else []
        self.cap_cache = {}
        self.key_times = sorted(L["_at"] for s in tl.scenes for L in s["layers"] if L.get("key"))
        self.live = F.LiveBackground(self.W, self.H, tl.bg, tl.accent, tl.text) if tl.energy == "high" else None
        self.screens = {}; self.words_cache = {}
        self.beat = None  # seconds per beat, set when the music is known
        self.pal = S.Palette(tl.accent, tl.bg, tl.light, tl.ink)
        self.studio = S.StudioBackground(self.W, self.H, self.pal)
        self.env = None
        self.chips = [(s["start"], s["chip"]) for s in tl.scenes if s.get("chip")]

    def color(self, v, default):
        if v is None: return default
        if v == "accent": return self.tl.accent
        if v == "text": return self.tl.text
        if v == "dark": return self.tl.dark
        return hex_rgb(v, self.tl.text)

    def image(self, src):
        p = self.tl.path(src)
        if p not in self.img_cache:
            if not p or not os.path.isfile(p):
                raise FileNotFoundError(f"image not found: {src}")
            self.img_cache[p] = Image.open(p).convert("RGBA")  # keep transparency (logos, cut-outs)
        return self.img_cache[p]

    def _watermark(self):
        lg = Image.open(self.tl.logo).convert("RGBA")
        s = min(220 / lg.width, 80 / lg.height)  # wide logos up to 220 px, square ones up to 80 px tall
        lg = lg.resize((max(1, round(lg.width * s)), max(1, round(lg.height * s))), Image.LANCZOS)
        lg.putalpha(lg.getchannel("A").point(lambda v: int(v * 0.6)))
        pill = Image.new("RGBA", (lg.width + 32, lg.height + 24), (0, 0, 0, 0))
        ImageDraw.Draw(pill).rounded_rectangle((0, 0, pill.width - 1, pill.height - 1), 20, fill=(255, 255, 255, 120))
        pill.alpha_composite(lg, (16, 12))
        return pill

    def sprite(self, L):
        key = id(L)
        if key in self.sprites:
            return self.sprites[key]
        t = L.get("type")
        if t == "image":
            im = self.image(L["src"])
            if L.get("crop"):
                im = im.crop(tuple(int(v) for v in L["crop"]))
            if "w" in L and "h" in L:
                im = M.cover(im, int(L["w"]), int(L["h"]))
            elif "h" in L:
                h = int(L["h"]); im = im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)
            else:
                w = int(L.get("w", 820)); im = im.resize((w, max(1, round(im.height * w / im.width))), Image.LANCZOS)
            shape = L.get("shape", "rounded"); rad = int(L.get("radius", 36))
            inner = im.convert("RGBA")
            if shape == "circle":
                side = min(inner.size); inner = M.cover(im, side, side).convert("RGBA")
                inner.putalpha(ImageChops.multiply(inner.getchannel("A"), M.circle_mask(inner.size)))
            elif shape == "rounded":
                inner.putalpha(ImageChops.multiply(inner.getchannel("A"), M.round_mask(inner.size, rad)))
            if L.get("border", True):
                inner, _ = M.glow_border(inner, self.tl.accent, rad, shape=shape)
            sp = M.shadow_sprite(inner, 60, rad, shape=shape)
        elif t == "text":
            mode = self.tl.scenes[L["_scene"]]["mode"] if self.tl.style == "studio" else "dark"
            sp = M.text_sprite(L["text"], int(L.get("size", 140 if self.tl.style == "studio" else 104)), self.color(L.get("color"), self.pal.text(mode) if self.tl.style == "studio" else self.tl.text),
                               L.get("weight", "Black"), int(L.get("max_w", 980)), stroke=int(L.get("stroke", 0)))
        elif t == "tag":
            r_, g_, b_ = self.tl.accent  # readable text on the accent: dark on light accents, white on dark ones
            auto_fg = self.tl.dark if (0.2126 * r_ + 0.7152 * g_ + 0.0722 * b_) / 255 > 0.55 else (255, 255, 255)
            auto_bg = self.tl.accent
            if self.tl.style == "studio":
                auto_fg, auto_bg = self.pal.tag(self.tl.scenes[L["_scene"]]["mode"])
            sp = M.tag_sprite(L["text"], int(L.get("size", 120 if self.tl.style == "studio" else 92)), self.color(L.get("fg"), auto_fg),
                              self.color(L.get("bg"), auto_bg), float(L.get("rot", -3 if self.tl.style == "studio" else -2)))
        elif t == "label":
            sp = M.label_sprite(L["text"], int(L.get("size", 30)))
        elif t == "icon":
            bgc = self.color(L.get("bg"), None) if L.get("bg") else None
            col = self.color(L.get("color"), self.tl.accent)
            if self.tl.style == "studio" and not L.get("bg") and not L.get("color"):
                mode = self.tl.scenes[L["_scene"]]["mode"]
                col, bgc = ((self.tl.accent, (255, 255, 255)) if mode == "accent" else ((255, 255, 255), self.tl.accent))
            sp = F.icon_sprite(L.get("name", "check"), int(L.get("size", 230 if self.tl.style == "studio" else 200)), col, bgc)
        elif t == "badge":
            sp = F.badge_sprite(L.get("text", "NEW"), int(L.get("size", 300)), self.color(L.get("fg"), self.tl.dark),
                                self.color(L.get("bg"), self.tl.accent), self.color(L.get("ring"), self.tl.text))
        elif t == "card":
            sp = M.card_sprite(L.get("title", ""), L.get("subtitle", ""), self.tl.accent, self.tl.dark, self.tl.text, int(L.get("w", 880)))
        else:
            raise ValueError(f"unknown layer type: {t}")
        self.sprites[key] = sp
        return sp

    def counter_sprite(self, L, t):
        dur = float(L.get("dur", 1.2))
        p = M.ENTER(M.clamp01((t - L["_at"]) / dur))
        v = M.lerp(float(L.get("from", 0)), float(L["to"]), p)
        txt = M.counter_text(L.get("prefix", ""), v, L.get("suffix", ""), int(L.get("decimals", 0)), L.get("sep", ","))
        k = ("c", id(L), txt)
        if k not in self.sprites:
            self.sprites[k] = M.text_sprite(txt, int(L.get("size", 190)), self.color(L.get("color"), self.tl.text), "Black")
        return self.sprites[k]

    def typed_sprite(self, L, frac):
        txt = str(L["text"]); n = max(1, round(len(txt) * frac)); k = ("t", id(L), n)
        if k not in self.sprites:
            self.sprites[k] = M.text_sprite(txt[:n], int(L.get("size", 104)), self.color(L.get("color"), self.tl.text),
                                            L.get("weight", "Black"), int(L.get("max_w", 980)))
        return self.sprites[k]

    # =================== studio look (approved house style) ===================
    @staticmethod
    def popk(t, t0, base=0.3):
        if t < t0:
            return 0.0, 0.0
        k = (t - t0) / (base / 1.35)
        return 0.6 + 0.4 * M.settle(min(1.0, k)), min(1.0, k / 0.35)

    def put(self, c, sp, cx, cy, e=1.0, a=1.0, rot=0.0):
        if a <= 0.01 or e <= 0.01:
            return
        if abs(e - 1) > 0.003:
            sp = sp.resize((max(1, round(sp.width * e)), max(1, round(sp.height * e))), Image.BILINEAR)
        if rot:
            sp = sp.rotate(rot, resample=Image.BICUBIC, expand=True)
        M.paste_rgba(c, M.with_alpha(sp, a), cx - sp.width / 2, cy - sp.height / 2)

    def draw_dyn(self, c, L, t, scene, mode):
        typ = L["type"]; at = L["_at"]; until = L["_until"]; P = self.pal
        if t < at - 1e-6 and typ not in ("drag",):
            return
        if t >= until:
            return
        x = float(L.get("x", self.W / 2)); y = float(L.get("y", self.H / 2))
        if typ == "window":
            e, a = self.popk(t, at, 0.32)
            wd, ht = int(L.get("w", 860)), int(L.get("h", 560))
            sp = S.window_sprite(wd, ht, P.light, P.line, P.chrome, P.muted, bool(L.get("zone")))
            if L.get("src"):
                sp = sp.copy(); inner = self.image(L["src"])
                iw = wd - 80; ih = max(1, round(inner.height * iw / inner.width))
                inner = inner.resize((iw, ih), Image.LANCZOS).crop((0, 0, iw, min(ih, ht - 110)))
                sp.alpha_composite(inner, (60 + 40, 60 + 90))
            self.put(c, sp, x, y, e, a)
            drop = self.tl.t(L.get("drop_at"), None) if L.get("drop_at") is not None else None
            if drop is not None and t >= drop and L.get("zone"):
                q = 1 - M.ENTER(min(1, (t - drop) / 0.5)); zw, zh = (wd - 140) * e, (ht - 180) * e; zy = y + 35 * e
                ImageDraw.Draw(c).rounded_rectangle((x - zw / 2, zy - zh / 2, x + zw / 2, zy + zh / 2), 30,
                                                    fill=P.accent + (int(30 + 90 * q),), outline=P.accent + (255,), width=7)
                ec, ac = self.popk(t, drop + 0.12, 0.3)
                self.put(c, F.icon_sprite("check", 130, (255, 255, 255), P.accent), x, zy, ec, ac)
        elif typ == "drag":
            img = self.image(L["src"]); w = int(L.get("w", 190))
            sp = S.shadowed(img.resize((w, max(1, round(img.height * w / img.width))), Image.LANCZOS), 26, 140, 20, 60)
            sx, sy = L.get("from", [205, 1010]); tx, ty = L.get("to", [540, 665])
            t_go = at; t_drop = self.tl.t(L.get("drop"), at + 0.9)
            appear = scene["start"]
            if t < t_go:
                e, a = self.popk(t, appear, 0.3); fx_, fy_, rot = sx, sy, 0
            elif t < t_drop:
                k = M.IN_OUT((t - t_go) / max(0.1, t_drop - t_go))
                fx_, fy_ = M.lerp(sx, tx, k), M.lerp(sy, ty, k) - 140 * math.sin(math.pi * k)
                e, a, rot = 1.0 + 0.08 * math.sin(math.pi * k), 1.0, -8 * math.sin(math.pi * k)
            else:
                k = M.ENTER(min(1, (t - t_drop) / 0.22)); fx_, fy_, e, a, rot = tx, ty, 1 - 0.6 * k, 1 - k, 0
            self.put(c, sp, fx_, fy_, e, a, rot)
            if t_go <= t < t_drop + 0.25:
                S.draw_cursor(c, fx_ + 40, fy_ + 50)
        elif typ == "cursor":
            pts = sorted((self.tl.t(p.get("at"), at), float(p["x"]), float(p["y"])) for p in L.get("path", []))
            if not pts:
                return
            if t <= pts[0][0]:
                cx_, cy_ = pts[0][1], pts[0][2]
            elif t >= pts[-1][0]:
                cx_, cy_ = pts[-1][1], pts[-1][2]
            else:
                for (t0, x0, y0), (t1, x1, y1) in zip(pts, pts[1:]):
                    if t0 <= t <= t1:
                        k = M.IN_OUT((t - t0) / max(1e-3, t1 - t0))
                        cx_, cy_ = M.lerp(x0, x1, k), M.lerp(y0, y1, k) - 40 * math.sin(math.pi * k)
                        break
            press = 1.0
            for ck in L.get("clicks", []):
                tc = self.tl.t(ck.get("at"), at)
                for j in range(2 if ck.get("double") else 1):
                    tt = tc + j * 0.14
                    if 0 <= t - tt < 0.08:
                        press = 0.88
                    S.ripple(c, t, tt, cx_, cy_, P.accent if mode != "accent" else (255, 255, 255))
            e, a = self.popk(t, at, 0.25)
            S.draw_cursor(c, cx_, cy_, press * e)
        elif typ == "ring":
            full = self.tl.t(L.get("full_at"), until)
            p = M.IN_OUT(M.clamp01((t - at) / max(0.5, full - at)))
            R = int(L.get("radius", 200)); e, a = self.popk(t, at, 0.32)
            self.put(c, S.ring_sprite(R, p, P.graphite, P.accent), x, y, e, a)
            pul = 1 + 0.05 * math.sin((t - at) * 9)
            self.put(c, F.icon_sprite(L.get("icon", "bolt"), int(R * 1.15), (255, 255, 255), P.accent), x, y, e * pul, a)
            checks = [self.tl.t(v, None) for v in L.get("checks", [])]
            widths = (430, 360, 470, 400)
            for j, tk in enumerate(checks):
                tj = at + j * 0.07
                if t < tj:
                    continue
                k = M.ENTER(min(1, (t - tj) / 0.22)); al = min(1, (t - tj) / 0.09)
                yy = y + R + 110 + j * 82; x0 = x - 240 + (1 - k) * 160
                d = ImageDraw.Draw(c); done = tk is not None and t >= tk
                d.rounded_rectangle((x0 + 60, yy - 13, x0 + 60 + widths[j % 4], yy + 13), 13,
                                    fill=((255, 255, 255) + (int(220 * al),)) if done else (P.graphite + (int(255 * al),)))
                if done:
                    ec, ac = self.popk(t, tk, 0.25)
                    self.put(c, F.icon_sprite("check", 58, (255, 255, 255), P.accent), x0 + 14, yy, ec, ac * al)
                else:
                    d.ellipse((x0 - 15, yy - 29, x0 + 43, yy + 29), outline=P.graphite + (int(255 * al),), width=6)
        elif typ == "clock":
            e, a = self.popk(t, at, 0.34)
            self.put(c, S.clock_sprite(int(L.get("size", 380)), t - at, P.accent, P.line, P.ink), x, y, e, a)
        elif typ == "bubble":
            side = L.get("side", "left")
            sw = (P.accent, P.dark, P.light) if L.get("swatches") else None
            sp = S.bubble_sprite(L["text"], side, P.panel if side == "left" else P.accent, sw)
            if t < at:
                return
            k = M.ENTER(min(1, (t - at) / 0.24)); e = 0.6 + 0.4 * M.settle(min(1, (t - at) / 0.24)); a = min(1, (t - at) / 0.08)
            cx_ = (70 + sp.width / 2 - 40 - (1 - k) * 160) if side == "left" else (self.W - 70 - sp.width / 2 + 40 + (1 - k) * 160)
            self.put(c, sp, cx_, y, e, a)
        elif typ == "cards":
            items = L.get("items", ["Hook 1", "Hook 2", "Hook 3"]); ys = L.get("ys") or [390 + j * 170 for j in range(len(items))]
            pick = L.get("pick"); tp = self.tl.t(pick.get("at"), None) if pick else None; pi = int(pick.get("index", 1)) if pick else -1
            for j, lab in enumerate(items):
                tj = at + j * 0.07
                if t < tj:
                    continue
                k = M.settle(min(1, (t - tj) / 0.25)); al = min(1, (t - tj) / 0.075); esc, hl = 1.0, False
                if tp is not None and t >= tp:
                    q = M.ENTER(min(1, (t - tp) / 0.18))
                    if j == pi:
                        esc, hl = 1 + 0.07 * q, True
                    else:
                        al *= 1 - 0.65 * q
                self.put(c, S.hook_card(lab, 1, 150, hl, P.accent, P.line), x + (1 - k) * 900, ys[j], esc, al)
            sa = self.tl.t(L.get("script_at"), None) if L.get("script_at") is not None else None
            if sa is not None and t >= sa:
                k = M.ENTER(min(1, (t - sa) / 0.25)); al = min(1, (t - sa) / 0.075)
                if tp is not None and t >= tp:
                    al *= 1 - 0.65 * M.ENTER(min(1, (t - tp) / 0.18))
                self.put(c, S.hook_card(L.get("script_label", "Script"), 3, 220, False, P.accent, P.line), x, ys[-1] + 235 + (1 - k) * 300, 1.0, al)
            if tp is not None and t >= tp:
                cy_ = ys[pi]
                ec, ac = self.popk(t, tp, 0.3)
                self.put(c, F.icon_sprite("check", 110, (255, 255, 255), P.accent), x + 380, cy_ - 60, ec, ac)
                k = M.ENTER(min(1, (t - tp) / 0.11))
                S.draw_cursor(c, M.lerp(x + 320, x + 150, k), M.lerp(cy_ + 200, cy_ + 40, k), 0.88 if 0 <= t - tp < 0.08 else 1.0)
                S.ripple(c, t, tp, x + 150, cy_ + 40, P.accent)
                S.sparkles(c, t, tp, x, cy_, 10, 4, (255, 255, 255), (300, 520))
        elif typ == "header":
            e, a = self.popk(t, at, 0.32)
            self.put(c, S.header_sprite(L["text"], L.get("icon", "star"), P.panel, P.graphite, P.accent), x, y, e, a)
        elif typ == "or":
            e, a = self.popk(t, at, 0.3)
            self.put(c, S.or_divider(P.text(mode), P.accent), x, y, e, a)
        elif typ == "wave":
            if self.env is None and self.tl.voice:
                self.env = S.voice_envelope(self.tl.voice)
            if self.env is not None:
                e, a = self.popk(t, at, 0.3)
                self.put(c, S.wave_sprite(self.env, t, int(L.get("w", 820)), P.accent if mode != "accent" else (255, 255, 255)), x, y, e, a)

    def frame_studio(self, t):
        tl, P = self.tl, self.pal
        scene = next((s for s in tl.scenes if s["start"] <= t < s["end"]), tl.scenes[-1]); mode = scene["mode"]
        bg = scene["bg"]
        if bg.get("type") == "image":
            c = self.background(scene, t)
        elif bg.get("type") == "color" and mode not in ("accent",):
            c = Image.new("RGBA", (self.W, self.H), hex_rgb(bg.get("color", "#000000")) + (255,))
        else:
            c = self.studio.frame(t, mode)
        for L in scene["layers"]:
            typ = L.get("type")
            if typ in ("window", "drag", "cursor", "ring", "clock", "bubble", "cards", "header", "or", "wave"):
                self.draw_dyn(c, L, t, scene, mode); continue
            vis, dx, dy, s, a, chars = transform(L, t, scene["end"])
            if not vis or a <= 0.01:
                continue
            cx = float(L.get("x", self.W / 2)) + dx; cy = float(L.get("y", self.H / 2)) + dy
            if L.get("rings"):
                S.rings(c, t - L["_at"], cx, cy, (255, 255, 255) if mode != "light" else P.accent, 200, 640, 1.0, 90)
            if typ == "screen":
                sp = self.screen_sprite(L, t)
            elif typ == "words":
                sp = self.words_sprite(L, t, self.caption_highlight(scene))
                if sp is None:
                    continue
            elif typ == "counter":
                sp = self.counter_sprite(L, t)
            elif L.get("enter") == "type" and typ == "text":
                sp = self.typed_sprite(L, chars)
            else:
                sp = self.sprite(L)
            if abs(s - 1) > 0.002:
                sp = sp.resize((max(1, round(sp.width * s)), max(1, round(sp.height * s))), Image.BILINEAR)
            if typ == "badge":
                sp = sp.rotate(6 * math.sin(t * 2.4), resample=Image.BICUBIC, expand=True)
            M.paste_rgba(c, M.with_alpha(sp, a), cx - sp.width / 2, cy - sp.height / 2)
            if L.get("key"):
                S.sparkles(c, t, L["_at"], cx, cy, 12, int(L["_at"] * 10), (255, 255, 255))
            if L.get("confetti"):
                S.confetti(c, t, L["_at"], [(255, 255, 255), P.dark, P.light, S.mix(P.accent, (255, 255, 255), 0.6)])
        if scene.get("confetti") is not None:
            S.confetti(c, t, scene["confetti"], [(255, 255, 255), P.dark, P.light, S.mix(P.accent, (255, 255, 255), 0.6)])
        # camera: punch-in at every cut, punch + shake + flash on key moments
        esc, dx, dy, fl = 1.0, 0.0, 0.0, 0.0
        since = t - scene["start"]
        if scene["i"] > 0 and since < 0.3:
            esc *= 1.0 + 0.07 * (1 - M.ENTER(min(1, since / 0.21)))
        for kt in self.key_times:
            k = t - kt
            if 0 <= k < 0.5:
                esc *= 1.0 + 0.09 * (1 - M.ENTER(min(1, k / 0.3)))
                if k < 0.3:
                    amp = 16 * (1 - k / 0.3); dx += amp * math.sin(k * 95); dy += amp * math.cos(k * 77)
                if k < 0.2:
                    fl = max(fl, 0.42 * (1 - k / 0.2))
        c = S.punch(c, esc, dx, dy)
        tr = scene.get("transition", "slash")
        if scene["i"] > 0 and tr == "slash" and since < 0.24:
            S.slash(c, since / 0.24, P.dark if mode == "accent" else P.accent)
        elif scene["i"] > 0 and tr == "glitch" and since < 0.14:
            c = F.glitch(c, since / 0.14, seed=scene["i"])
        elif scene["i"] > 0 and tr == "whip" and since < 0.18:
            c = F.whip(c, since / 0.18, 1 if scene["i"] % 2 else -1)
        if fl > 0:
            c.alpha_composite(Image.new("RGBA", c.size, (255, 255, 255, int(255 * fl))))
        # step chip, watermark, progress bar
        act = [ch for ch in self.chips if ch[0] <= t]
        if act:
            t0, txt = act[-1]; lay = S.chip_sprite(txt, P.panel, P.graphite, P.accent)
            k = M.settle(min(1, (t - t0) / 0.24), 0.06)
            M.paste_rgba(c, lay, M.lerp(-lay.width, 24, k), 100 - lay.height / 2)
        if self.tl.logo:
            if not hasattr(self, "_wm_small"):
                lg = Image.open(self.tl.logo).convert("RGBA"); sc = min(80 / lg.height, 220 / lg.width)
                self._wm_small = S.shadowed(lg.resize((max(1, round(lg.width * sc)), max(1, round(lg.height * sc))), Image.LANCZOS), 14, 120, 8, 30)
            M.paste_rgba(c, self._wm_small, self.W - 44 - self._wm_small.width + 30, 100 - self._wm_small.height / 2 + 4)
        F.progress_bar(c, min(1, t / max(0.1, tl.duration)), (255, 255, 255) if mode == "accent" else P.accent)
        words_on = any(L.get("type") == "words" and L["_at"] <= t < L["_until"] for L in scene["layers"])
        if self.cap_groups and not words_on:
            for (s0, e0, g) in self.cap_groups:
                if s0 <= t < e0:
                    g2 = [k for k in g if tl.words[k]["w"]] or g
                    cur = max([k for k in g2 if tl.words[k]["start"] <= t], default=g2[0])
                    ws = [re.sub(r"[.,;:!?]+$", "", tl.words[k]["w"]).upper() for k in g2]
                    S.caption_pill(c, ws, g2.index(cur), t, tl.words[cur]["start"], P.pill(mode), tl.cap_y + 55)
                    break
        return c

    # ---------- dynamic layers ----------
    def screen_sprite(self, L, t):
        k = id(L)
        if k not in self.screens:
            self.screens[k] = F.Screen(self.image(L["src"]), int(L.get("w", 620)), self.tl.accent, L.get("frame", "phone"))
        sc = self.screens[k]
        off, vel = F.keyframes_value(L["_scroll"], t)
        marks = []
        for m in L["_marks"]:
            if m["_at"] <= t < m["_until"]:
                marks.append({"rect": m["rect"], "type": m.get("type", "circle"), "p": M.clamp01((t - m["_at"]) / 0.35),
                              "color": self.color(m.get("color"), self.tl.accent)})
        taps, prev = [], None
        for tp in L["_taps"]:
            q = t - tp["_at"]
            if -0.4 <= q < 0.55:
                sx, sy = (prev["x"], prev["y"]) if prev else (tp["x"] + 260, tp["y"] + 520)
                e = M.ENTER(M.clamp01((q + 0.4) / 0.4))
                fx_ = M.lerp(sx, tp["x"], e); fy_ = M.lerp(sy, tp["y"], e) - 120 * math.sin(math.pi * e)  # finger travels on an arc
                taps.append({"x": tp["x"], "y": tp["y"], "fx": fx_, "fy": fy_, "q": q})
            prev = tp
        return sc.render(off, vel, marks, taps, t)

    def words_sprite(self, L, t, hl=None):
        """kinetic type: the spoken words land one by one, big, the current one in the accent"""
        idx = [i for i in range(L["_from"], L["_to"] + 1) if i < len(self.tl.words) and self.tl.words[i]["start"] <= t and self.tl.words[i]["w"]]
        if not idx:
            return None
        cur = idx[-1]; age = t - self.tl.words[cur]["start"]
        pop = round(min(1.0, age / 0.16), 1)
        key = (id(L), cur, pop, str(hl))
        on_col = self.tl.text if hl == ("swap",) else self.tl.accent
        if key in self.words_cache:
            return self.words_cache[key]
        size = int(L.get("size", 132)); maxw = int(L.get("max_w", 960))
        ws = [re.sub(r"[.,;:!?]+$", "", self.tl.words[i]["w"]).upper() for i in idx]
        f = M.font("Black", size); gap = int(size * 0.28)
        lines, cur_line, wsum = [], [], 0
        for j, w in enumerate(ws):
            ww = f.getlength(w)
            if cur_line and wsum + gap + ww > maxw:
                lines.append(cur_line); cur_line, wsum = [], 0
            cur_line.append((j, w, ww)); wsum += (gap if wsum else 0) + ww
        lines.append(cur_line)
        lines = lines[-3:]
        lh = int(size * 1.08)
        im = Image.new("RGBA", (maxw + 120, lh * len(lines) + 80), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        for li, line in enumerate(lines):
            tot = sum(w for _, _, w in line) + gap * (len(line) - 1); x = (im.width - tot) / 2; y = 40 + li * lh
            for (j, w, ww) in line:
                last = j == len(ws) - 1
                if last and pop < 1:
                    fs = int(size * (1.25 - 0.25 * M.ENTER(pop))); ff = M.font("Black", fs)
                    d.text((x - (ff.getlength(w) - ww) / 2, y - (fs - size) / 2), w, font=ff, fill=on_col + (255,), stroke_width=8, stroke_fill=(0, 0, 0, 255))
                else:
                    d.text((x, y), w, font=f, fill=(on_col if last else self.color(L.get("color"), self.tl.text)) + (255,), stroke_width=8, stroke_fill=(0, 0, 0, 255))
                x += ww + gap
        self.words_cache[key] = im
        return im

    # ---------- backgrounds ----------
    def background(self, scene, t):
        bg = scene["bg"]; kind = bg.get("type", "brand")
        if kind == "brand":
            if self.live is not None:
                return self.live.frame(t)
            c = self.brand_bg.copy(); M.draw_grid(c, t); return c
        if kind == "color":
            return Image.new("RGBA", (self.W, self.H), hex_rgb(bg.get("color", "#000000")) + (255,))
        if kind == "image":
            key = (scene["i"], "img")
            if key not in self.bg_cache:
                im = self.image(bg["src"])
                if bg.get("crop"):
                    im = im.crop(tuple(int(v) for v in bg["crop"]))
                base = M.cover(im, int(self.W * 1.12), int(self.H * 1.12), fx=bg.get("fx", 0.5), fy=bg.get("fy", 0.5))
                if bg.get("blur", 0):
                    base = base.filter(ImageFilter.GaussianBlur(int(bg["blur"])))
                base = base.convert("RGBA")
                dim = float(bg.get("dim", 0.0))
                if dim:
                    base.alpha_composite(Image.new("RGBA", base.size, (0, 0, 0, int(255 * dim))))
                self.bg_cache[key] = base
            base = self.bg_cache[key]
            z0, z1 = bg.get("zoom", [1.0, 1.06])
            span = max(0.01, scene["end"] - scene["start"])
            z = M.lerp(z0, z1, M.IN_OUT(M.clamp01((t - scene["start"]) / span)))
            cw, ch = int(base.width / (1.12 * z) * 1.0), int(base.height / (1.12 * z))
            x0 = (base.width - cw) // 2; y0 = (base.height - ch) // 2
            return base.crop((x0, y0, x0 + cw, y0 + ch)).resize((self.W, self.H), Image.BILINEAR)
        raise ValueError(f"unknown background type: {kind}")

    # ---------- captions ----------
    def _caption_groups(self):
        groups, cur = [], []
        for k, w in enumerate(self.tl.words):
            if cur and (len(cur) >= self.tl.cap_max or w["start"] - self.tl.words[cur[-1]]["end"] > 0.6
                        or self.tl.words[cur[-1]]["w"][-1:] in ".?!,:;"):
                groups.append(cur); cur = []
            cur.append(k)
        if cur:
            groups.append(cur)
        out = []
        for gi, g in enumerate(groups):
            s = self.tl.words[g[0]]["start"]
            e = self.tl.words[groups[gi + 1][0]]["start"] if gi + 1 < len(groups) else self.tl.words[g[-1]]["end"] + 0.5
            e = min(e, self.tl.words[g[-1]]["end"] + 0.7)
            out.append((s, e, g))
        return out

    def caption_highlight(self, scene):
        """the spoken word is in the accent color, unless the scene background is close to the accent"""
        if scene.get("mode") == "accent":
            return ("swap",)
        bg = scene["bg"]
        if bg.get("type") == "color":
            c = hex_rgb(bg.get("color", "#000000"))
            if sum(abs(a - b) for a, b in zip(c, self.tl.accent)) < 120:
                return ("swap",)  # on an accent-colored scene: spoken word in white, the others in the brand's dark
        return self.tl.accent

    def caption(self, canvas, t, scene=None):
        hl = self.caption_highlight(scene) if scene else self.tl.accent
        for (s, e, g) in self.cap_groups:
            if s <= t < e:
                cur = max([k for k in g if self.tl.words[k]["start"] <= t], default=g[0])
                key = (g[0], cur, hl)
                if key not in self.cap_cache:
                    self.cap_cache[key] = self._caption_sprite(g, cur, hl)
                sp = self.cap_cache[key]
                M.paste_rgba(canvas, sp, (self.W - sp.width) / 2, self.tl.cap_y - 20)
                return

    def _caption_sprite(self, g, cur, hl=None):
        g = [k for k in g if self.tl.words[k]["w"]] or g
        if cur not in g:
            cur = max([k for k in g if k <= cur], default=g[0])
        ws = [re.sub(r"[.,;:!?]+$", "", self.tl.words[k]["w"]) for k in g]
        if self.tl.cap_upper:
            ws = [w.upper() for w in ws]
        size, gap = 92, 26
        while True:
            f = M.font("Black", size); fa = M.font("Black", round(size * 1.13))
            widths = [(fa if g[i] == cur else f).getlength(w) for i, w in enumerate(ws)]
            total = sum(widths) + gap * (len(ws) - 1)
            if total <= 980 or size <= 50:
                break
            size -= 4
        im = Image.new("RGBA", (int(total) + 40, int(size * 1.5) + 40), (0, 0, 0, 0))
        d = ImageDraw.Draw(im); x = 20
        for i, w in enumerate(ws):
            on = g[i] == cur
            d.text((x, 20 + (0 if on else 8)), w, font=fa if on else f, fill=(((self.tl.text if on else self.tl.dark) if hl == ("swap",) else ((hl or self.tl.accent) if on else self.tl.text)) + (255,)),
                   stroke_width=9, stroke_fill=(0, 0, 0, 255))
            x += widths[i] + gap
        return im

    # ---------- one frame ----------
    def frame(self, t):
        if self.tl.style == "studio":
            return self.frame_studio(t)
        scene = next((s for s in self.tl.scenes if s["start"] <= t < s["end"]), self.tl.scenes[-1])
        c = self.background(scene, t)
        c.alpha_composite(self.vignette)
        for L in scene["layers"]:
            vis, dx, dy, s, a, chars = transform(L, t, scene["end"])
            if not vis or a <= 0.01:
                continue
            if L.get("type") == "screen":
                sp = self.screen_sprite(L, t)
            elif L.get("type") == "words":
                sp = self.words_sprite(L, t, self.caption_highlight(scene))
                if sp is None:
                    continue
            elif L.get("type") == "counter":
                sp = self.counter_sprite(L, t)
            elif L.get("enter") == "type" and L.get("type") == "text":
                sp = self.typed_sprite(L, chars)
            else:
                sp = self.sprite(L)
            if abs(s - 1) > 0.002:
                sp = sp.resize((max(1, round(sp.width * s)), max(1, round(sp.height * s))), Image.BILINEAR)
            sp = M.with_alpha(sp, a)
            if L.get("type") == "badge":
                sp = sp.rotate(6 * math.sin(t * 2.4), resample=Image.BICUBIC, expand=True)
            cx = float(L.get("x", self.W / 2)) + dx; cy = float(L.get("y", self.H / 2)) + dy
            M.paste_rgba(c, sp, cx - sp.width / 2, cy - sp.height / 2)
            if L.get("key") and self.tl.energy == "high":
                F.burst(c, cx, cy, t - L["_at"], [self.tl.accent, self.tl.text, (255, 255, 255)], seed=int(L["_at"] * 100))
        words_on = any(L.get("type") == "words" and L["_at"] <= t < L["_until"] for L in scene["layers"])
        if self.cap_groups and not words_on:
            self.caption(c, t, scene)
        if self.wm is not None and not scene["bg"].get("hide_watermark"):
            M.paste_rgba(c, self.wm, self.W - self.wm.width - 44, 70)
        # cut transitions: whip / glitch / punch / flash (dopamine mode alternates them)
        tr = scene.get("transition", "punch"); since = t - scene["start"]
        if scene["i"] > 0 and tr == "glitch" and since < 0.14:
            c = F.glitch(c, since / 0.14, seed=scene["i"])
        elif scene["i"] > 0 and tr == "whip" and since < 0.18:
            c = F.whip(c, since / 0.18, 1 if scene["i"] % 2 else -1)
        elif scene["i"] > 0 and tr == "flash" and since < 0.12:
            c.alpha_composite(Image.new("RGBA", c.size, (255, 255, 255, int(200 * (1 - since / 0.12)))))
        if self.beat and self.tl.energy == "high":  # the frame breathes on the beat
            ph = (t % self.beat) / self.beat; downbeat = int(t / self.beat) % 4 == 0
            pz = (0.016 if downbeat else 0.008) * math.exp(-ph * 7)
            if pz > 0.0015:
                big = c.resize((round(self.W * (1 + pz)), round(self.H * (1 + pz))), Image.BILINEAR)
                x0 = (big.width - self.W) // 2; y0 = (big.height - self.H) // 2
                c = big.crop((x0, y0, x0 + self.W, y0 + self.H))
        if self.tl.energy == "high":
            F.progress_bar(c, min(1, t / max(0.1, self.tl.duration)), self.tl.accent)
        # camera punch at each cut (full screen = slower: DUR_BIG)
        if scene["punch"] and tr == "punch" and t - scene["start"] < M.DUR_BIG and scene["i"] > 0:
            z = 1.035 - 0.035 * M.ENTER((t - scene["start"]) / M.DUR_BIG)
            big = c.resize((round(self.W * z), round(self.H * z)), Image.BILINEAR)
            x0 = (big.width - self.W) // 2; y0 = (big.height - self.H) // 2
            c = big.crop((x0, y0, x0 + self.W, y0 + self.H))
        # key moment: short flash + shake that settles
        for kt in self.key_times:
            if 0 <= t - kt < 0.28:
                q = (t - kt) / 0.28
                amp = 14 * (1 - q) ** 2
                rnd = random.Random(int(t * 1000))
                c = c.transform(c.size, Image.AFFINE, (1, 0, rnd.uniform(-amp, amp), 0, 1, rnd.uniform(-amp, amp)),
                                resample=Image.BILINEAR, fillcolor=self.tl.bg + (255,))
                fa = 0.5 * (1 - M.ENTER(min(1, (t - kt) / 0.18)))
                if fa > 0.01:
                    c.alpha_composite(Image.new("RGBA", c.size, (255, 255, 255, int(255 * fa))))
        return c


# ---------------- sound events from the timeline ----------------
def studio_events(tl):
    """house style: every cut, entrance and action gets its own effect (varied, never the same twice in a row)"""
    ev = []
    for s in tl.scenes:
        if s["i"] > 0 and s.get("sfx") != "none":
            ev.append((s["start"], "whoosh"))
        for L in s["layers"]:
            typ = L.get("type"); at = max(0.0, L["_at"])
            if L.get("sfx") == "none":
                continue
            if L.get("sfx"):
                ev.append((at, L["sfx"])); continue
            if L.get("key"):
                ev += [(at, "impact"), (at + 0.02, "shine")]
            elif typ in ("tag", "icon", "badge", "text", "header", "or"):
                ev.append((at, "pop"))
            elif typ in ("image", "window", "screen", "card"):
                ev.append((at, "whoosh"))
            elif typ == "bubble":
                ev.append((at, "pop"))
            elif typ == "counter":
                ev.append((at, "counter"))
            if typ == "cursor":
                for ck in L.get("clicks", []):
                    tc = tl.t(ck.get("at"), at); ev.append((tc, "tick"))
                    if ck.get("double"):
                        ev.append((tc + 0.14, "tick"))
            if typ == "drag":
                ev.append((at, "whoosh")); ev.append((tl.t(L.get("drop"), at + 0.9), "pop"))
            if typ == "cards":
                ev.append((at, "whoosh"))
                if L.get("pick"):
                    tp = tl.t(L["pick"].get("at"), at); ev += [(tp, "tick"), (tp + 0.05, "shine")]
            if typ == "ring":
                ev += [(tl.t(v, at), "tick") for v in L.get("checks", [])]
            if typ == "screen":
                ev += [(tp["_at"], "tick") for tp in L.get("_taps", [])]
            if L.get("enter") == "type" and typ == "text":
                n = len(str(L.get("text", ""))); td = min(1.0, 0.035 * n)
                ev += [(at + k * 0.07, "tick") for k in range(int(td / 0.07))]
        if s.get("confetti") is not None:
            ev.append((s["confetti"], "shine"))
    ev.sort(); out = []
    for t0, k in ev:  # thin out pile-ups, keep the variety
        if out and abs(out[-1][0] - t0) < 0.05 and out[-1][1] == k:
            continue
        out.append((t0, k))
    return out


def sound_events(tl):
    """about one effect per scene, on the main visual event; the key moment gets the impact"""
    if tl.style == "studio":
        return studio_events(tl)
    ev = []; prev_bg = None
    for s in tl.scenes:
        explicit = [(L["_at"], L["sfx"]) for L in s["layers"] if L.get("sfx") and L["sfx"] != "none"]
        keys = [(L["_at"], "impact") for L in s["layers"] if L.get("key") and not L.get("sfx")]
        counters = [(L["_at"], "counter") for L in s["layers"] if L.get("type") == "counter" and not L.get("sfx")]
        ev += explicit + keys + counters
        if s.get("sfx") == "none" or explicit or keys or counters:
            prev_bg = json.dumps(s["bg"], sort_keys=True); continue
        bgk = json.dumps(s["bg"], sort_keys=True)
        first = min(s["layers"], key=lambda L: L["_at"], default=None)
        if s["i"] > 0 and bgk != prev_bg:
            ev.append((s["start"], "whoosh"))
        elif first is not None and first.get("sfx") != "none":
            ev.append((first["_at"], "pop" if first.get("type") in ("tag", "text", "label", "card") else "whoosh"))
        prev_bg = bgk
    for s in tl.scenes:
        if tl.energy == "high" and s["i"] > 0 and s.get("sfx") != "none" and s.get("transition") == "glitch":
            ev.append((s["start"], "glitch"))
        for L in s["layers"]:
            if L.get("type") == "screen":
                ev += [(tp["_at"], "tick") for tp in L.get("_taps", [])]
                ks = L.get("_scroll", [])
                ev += [(t0, "whoosh") for (t0, y0), (t1, y1) in zip(ks, ks[1:]) if abs(y1 - y0) > 1500]
            if L.get("key") and tl.energy == "high":
                ev.append((max(0.0, L["_at"]), "riser"))
            if L.get("type") == "badge":
                ev.append((L["_at"], "pop"))
    # never the same kind twice in a row
    ev.sort(); out = []
    for t, k in ev:
        if out and out[-1][1] == k and k in ("pop", "whoosh"):
            k = "tick" if k == "pop" else "pop"
        out.append((t, k))
    return out


# ---------------- sync table ----------------
def _norm(w):
    return re.sub(r"[^\w]", "", w.lower())


def sync_report(tl):
    rows, worst = [], 0.0
    if not tl.words:
        return {"checked": 0, "worst_frames": None, "rows": []}
    for s in tl.scenes:
        for L in s["layers"]:
            if L.get("type") not in ("text", "tag", "counter", "card"):
                continue
            txt = L.get("text") or L.get("title") or ""
            if L.get("_hook"):
                rows.append({"text": txt[:40], "screen_t": 0.0, "diff_frames": 0.0, "pinned": False, "note": "hook: visible from frame 0"}); continue
            if L["_pinned"]:
                rows.append({"text": txt[:40], "screen_t": round(L["_at"], 3), "diff_frames": 0.0, "pinned": True}); continue
            first = _norm(txt.split()[0]) if txt.split() else ""
            cands = [w for w in tl.words if _norm(w["w"]) == first and abs(w["start"] - L["_at"]) < 2.0]
            if not cands:
                rows.append({"text": txt[:40], "screen_t": round(L["_at"], 3), "diff_frames": None, "pinned": False}); continue
            w = min(cands, key=lambda w: abs(w["start"] - L["_at"]))
            df = (L["_at"] - w["start"]) * tl.fps; worst = max(worst, abs(df))
            rows.append({"text": txt[:40], "word": w["w"], "speech_t": w["start"], "screen_t": round(L["_at"], 3),
                         "diff_frames": round(df, 2), "pinned": False})
    return {"checked": len(rows), "worst_frames": round(worst, 2), "rows": rows}


# ---------------- contact sheet ----------------
def contact_sheet(frames, path, cols=4):
    if not frames:
        return None
    tw, th = 270, 480; rows = math.ceil(len(frames) / cols)
    sheet = Image.new("RGB", (cols * (tw + 16) + 16, rows * (th + 56) + 16), (24, 24, 28))
    d = ImageDraw.Draw(sheet); f = M.font("ExtraBold", 26)
    for k, (t, im) in enumerate(frames):
        x = 16 + (k % cols) * (tw + 16); y = 16 + (k // cols) * (th + 56)
        d.text((x, y), f"{int(t // 60):02d}:{t % 60:04.1f}", font=f, fill=(230, 230, 230))
        sheet.paste(im.convert("RGB").resize((tw, th), Image.LANCZOS), (x, y + 40))
    sheet.save(path)
    return path


# ---------------- entry points ----------------
def render_stills(job, timeline, out_dir, times=None):
    tl = Timeline(timeline, base_dir=out_dir)
    r = Renderer(tl)
    if not times:
        times = [s["start"] + min(0.9, (s["end"] - s["start"]) * 0.6) for s in tl.scenes][:12]
    frames = []
    for k, t in enumerate(times):
        job.update(k / max(1, len(times)), f"Sketching the key frames ({k + 1} of {len(times)})")
        frames.append((t, r.frame(float(t))))
    p = contact_sheet(frames, os.path.join(out_dir, "style_frames.png"))
    return {"contact_sheet": p}


def render_video(job, timeline, out_dir, name="reel"):
    t0 = time.time()
    tl = Timeline(timeline, base_dir=out_dir)
    os.makedirs(out_dir, exist_ok=True)
    # 1) checks before spending time
    gaps = []
    for a, b in zip(tl.scenes, tl.scenes[1:]):
        if b["start"] - a["start"] > 3.05:
            gaps.append(f"scene {a['i']} holds {b['start'] - a['start']:.1f}s (rule: change focus every 3s or less)")
    curves_ok = sum(curve_check(L, s["end"], tl.fps) for s in tl.scenes for L in s["layers"])
    curves_total = sum(len(s["layers"]) for s in tl.scenes)
    # 2) audio
    job.update(0.02, "Mixing your voice, music and sound effects")
    events = sound_events(tl)
    keys = sorted(L["_at"] for s in tl.scenes for L in s["layers"] if L.get("key"))
    mix, arep = A.build_mix(job, out_dir, tl.duration, tl.voice, tl.music, events, tl.sfx, energy=tl.energy, key_times=keys)
    # 3) frames straight into ffmpeg
    r = Renderer(tl)
    r.beat = arep.get("beat_s")
    nfr = int(round(tl.duration * tl.fps))
    final = os.path.join(out_dir, safe_name(name) + ".mp4")
    tmp = os.path.join(out_dir, safe_name(name) + "_tmp.mp4")
    cmd = [ffmpeg(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{tl.W}x{tl.H}",
           "-r", str(tl.fps), "-i", "-", "-i", mix, "-map", "0:v", "-map", "1:a",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,"
                  "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"] + video_args() + AUDIO_ARGS + \
          ["-r", str(tl.fps), "-movflags", "+faststart", "-shortest", tmp]
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    sheet_at = sorted(set([0.0, 1.0] + [s["start"] + min(0.9, (s["end"] - s["start"]) * 0.6) for s in tl.scenes[1:]]
                          + [tl.duration - 0.5]))
    if len(sheet_at) > 12:
        step = len(sheet_at) / 12; sheet_at = [sheet_at[int(k * step)] for k in range(12)]
    want = {int(round(t * tl.fps)) for t in sheet_at}
    frames = []
    try:
        for k in range(nfr):
            t = k / tl.fps
            im = r.frame(t)
            if k in want:
                frames.append((t, im.copy()))
            proc.stdin.write(im.convert("RGB").tobytes())
            if k % 15 == 0:
                el = time.time() - t0; done = (k + 1) / nfr
                eta = el / max(done, 1e-3) * (1 - done)
                job.update(0.05 + 0.9 * done, f"Animating your Reel: {int(done * 100)}% (about {max(1, int(round(eta / 60)))} min left)" if eta >= 60 else f"Animating your Reel: {int(done * 100)}% (less than a minute left)")
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode(errors="replace"); proc.wait()
    if proc.returncode:
        raise RuntimeError("encoder failed: " + err[-800:])
    # 4) verify, then rename (never leave a half-written file under the final name)
    job.update(0.97, "Final quality check")
    info = probe_video(tmp)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    problems = []
    if v.get("pix_fmt") != "yuv420p": problems.append("pixel format")
    if (v.get("width"), v.get("height")) != (tl.W, tl.H): problems.append("size")
    if a is None: problems.append("no audio track")
    with open(tmp, "rb") as f:
        head = f.read(1 << 16)
    if head.find(b"moov") < 0 or (head.find(b"mdat") >= 0 and head.find(b"moov") > head.find(b"mdat")):
        problems.append("moov not at start (+faststart)")
    if problems:
        raise RuntimeError("export check failed: " + ", ".join(problems))
    if os.path.exists(final):
        os.remove(final)
    os.replace(tmp, final)
    sheet = contact_sheet(frames, os.path.join(out_dir, safe_name(name) + "_sheet.png"))
    sync = sync_report(tl)
    size_mb = os.path.getsize(final) / 1e6
    return {
        "video_path": final, "size_mb": round(size_mb, 1), "duration_s": round(tl.duration, 2),
        "video": f"{v.get('codec_name')} {v.get('profile')} L{v.get('level')} {v.get('width')}x{v.get('height')} {v.get('pix_fmt')}",
        "audio": arep, "contact_sheet": sheet,
        "checks": {
            "curves_ok": f"{curves_ok}/{curves_total} animations ease in and settle (no linear start, no hard stop)",
            "rhythm": gaps or "focus changes every 3s or less",
            "sync_worst_frames": sync["worst_frames"], "sync_rows": sync["rows"][:60],
            "fits_instagram": size_mb < 4000, "fits_whatsapp_16mb": size_mb < 16,
        },
        "render_time_s": round(time.time() - t0, 1),
    }


def make_small_copy(job, video_path, max_mb=15.0, width=720):
    """phone/WhatsApp copy under max_mb"""
    dur = media_duration(video_path)
    kbps = max(500, int((max_mb * 8000 * 0.92) / dur) - 128)
    h = int(round(width * 16 / 9 / 2) * 2)
    out = os.path.splitext(video_path)[0] + f"_{width}p.mp4"
    tmp = out + ".tmp.mp4"
    from util import run, h264_encoder
    enc = h264_encoder()
    extra = ["-profile:v", "main"] + (["-level:v", "3.1", "-preset", "medium"] if enc == "libx264" else [])
    run([ffmpeg(), "-v", "error", "-y", "-i", video_path, "-vf", f"scale={width}:{h}", "-c:v", enc, "-b:v", f"{kbps}k",
         "-maxrate", f"{int(kbps * 1.3)}k", "-bufsize", f"{kbps * 2}k"] + extra +
        ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", tmp])
    os.replace(tmp, out)
    return {"video_path": out, "size_mb": round(os.path.getsize(out) / 1e6, 1)}
