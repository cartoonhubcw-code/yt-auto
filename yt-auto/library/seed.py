"""Hand-made starter objects so the video bot has something on day one. The learner adds the rest."""
SEED = {
 "apple": {"parts": [
   {"t":"circle","c":[38,58],"r":24,"fill":"#e53935","stroke":"#8e1b1b","w":1.5},
   {"t":"circle","c":[62,58],"r":24,"fill":"#e53935","stroke":"#8e1b1b","w":1.5},
   {"t":"ellipse","c":[50,62],"rx":26,"ry":24,"fill":"#e53935"},
   {"t":"ellipse","c":[40,50],"rx":5,"ry":8,"fill":"#ff8a80"},
   {"t":"line","pts":[[50,36],[52,22]],"stroke":"#5d4037","w":2.5},
   {"t":"poly","pts":[[53,28],[68,18],[70,30],[58,34]],"fill":"#43a047","stroke":"#2e7d32","w":1}]},
 "tree": {"parts": [
   {"t":"rect","p":[43,55,14,42],"fill":"#6d4c41","stroke":"#4e342e","w":1.2},
   {"t":"circle","c":[50,34],"r":26,"fill":"#388e3c"},
   {"t":"circle","c":[30,46],"r":19,"fill":"#43a047"},
   {"t":"circle","c":[70,46],"r":19,"fill":"#43a047"},
   {"t":"circle","c":[50,24],"r":16,"fill":"#4caf50"}]},
 "ground": {"parts": [
   {"t":"rect","p":[0,60,100,40],"fill":"#8d6e63"},
   {"t":"rect","p":[0,60,100,10],"fill":"#66bb6a"}]},
 "arrow_down": {"parts": [
   {"t":"rect","p":[40,5,20,50],"fill":"#ffca28","stroke":"#f57f17","w":1.2},
   {"t":"poly","pts":[[22,52],[78,52],[50,95]],"fill":"#ffca28","stroke":"#f57f17","w":1.2}]},
 "earth": {"parts": [
   {"t":"circle","c":[50,50],"r":44,"fill":"#1e88e5","stroke":"#0d47a1","w":1.5},
   {"t":"poly","pts":[[28,30],[46,24],[52,40],[38,52],[26,46]],"fill":"#43a047"},
   {"t":"poly","pts":[[58,56],[76,50],[80,68],[64,78]],"fill":"#43a047"}]},
 "sun": {"parts": [
   {"t":"circle","c":[50,50],"r":24,"fill":"#ffd54f","stroke":"#ff8f00","w":2},
   {"t":"line","pts":[[50,6],[50,16]],"stroke":"#ffb300","w":3},
   {"t":"line","pts":[[50,84],[50,94]],"stroke":"#ffb300","w":3},
   {"t":"line","pts":[[6,50],[16,50]],"stroke":"#ffb300","w":3},
   {"t":"line","pts":[[84,50],[94,50]],"stroke":"#ffb300","w":3}]},
 "battery": {"parts": [
   {"t":"rect","p":[18,28,60,44],"radius":6,"fill":"#eceff1","stroke":"#455a64","w":2.5},
   {"t":"rect","p":[78,40,8,20],"radius":2,"fill":"#455a64"},
   {"t":"rect","p":[24,34,22,32],"radius":3,"fill":"#66bb6a"},
   {"t":"rect","p":[49,34,22,32],"radius":3,"fill":"#66bb6a"}]},
 "bolt": {"parts": [
   {"t":"poly","pts":[[56,4],[24,54],[46,54],[38,96],[76,40],[54,40]],"fill":"#ffd600","stroke":"#f9a825","w":2}]},
 "water_drop": {"parts": [
   {"t":"poly","pts":[[50,6],[74,48],[26,48]],"fill":"#29b6f6"},
   {"t":"circle","c":[50,62],"r":26,"fill":"#29b6f6","stroke":"#0277bd","w":1.5},
   {"t":"ellipse","c":[40,58],"rx":5,"ry":9,"fill":"#b3e5fc"}]},
 "moon": {"parts": [
   {"t":"circle","c":[50,50],"r":38,"fill":"#cfd8dc","stroke":"#90a4ae","w":2},
   {"t":"circle","c":[36,40],"r":8,"fill":"#b0bec5"},
   {"t":"circle","c":[62,60],"r":11,"fill":"#b0bec5"},
   {"t":"circle","c":[58,30],"r":5,"fill":"#b0bec5"}]},
}


# ---- more starter objects (built with small helpers) -------------------------------------------------------
import math as _m


def _wave(amp=24, cycles=2.0, phase=0.0, colour="#29b6f6", w=4.5):
    pts = [[round(6 + 88 * i / 30, 1), round(50 - amp * _m.sin(2 * _m.pi * cycles * i / 30 + phase), 1)] for i in range(31)]
    return {"parts": [{"t": "line", "pts": pts, "stroke": colour, "w": w}]}


def _arc(cx, cy, r, a0, a1, n=14):
    return [[round(cx + r * _m.cos(_m.radians(a0 + (a1 - a0) * i / n)), 1),
             round(cy + r * _m.sin(_m.radians(a0 + (a1 - a0) * i / n)), 1)] for i in range(n + 1)]


def _gear():
    pts = []
    for k in range(8):
        a = 2 * _m.pi * k / 8
        for da, rr in ((-0.20, 34), (-0.12, 45), (0.12, 45), (0.20, 34)):
            pts.append([round(50 + rr * _m.cos(a + da), 1), round(50 + rr * _m.sin(a + da), 1)])
    return {"parts": [{"t": "poly", "pts": pts, "fill": "#90a4ae", "stroke": "#455a64", "w": 1.5},
                      {"t": "circle", "c": [50, 50], "r": 15, "fill": "#eceff1", "stroke": "#455a64", "w": 1.5}]}


SEED.update({
    "sine_wave": _wave(),
    "sine_wave_red": _wave(colour="#ef5350", phase=_m.pi),
    "flat_line": {"parts": [{"t": "line", "pts": [[6, 50], [94, 50]], "stroke": "#66bb6a", "w": 4.5}]},
    "microphone": {"parts": [
        {"t": "rect", "p": [36, 8, 28, 48], "radius": 14, "fill": "#78909c", "stroke": "#37474f", "w": 2},
        {"t": "line", "pts": [[36, 24], [64, 24]], "stroke": "#cfd8dc", "w": 1.6},
        {"t": "line", "pts": [[36, 34], [64, 34]], "stroke": "#cfd8dc", "w": 1.6},
        {"t": "line", "pts": _arc(50, 46, 24, 0, 180), "stroke": "#37474f", "w": 3},
        {"t": "line", "pts": [[50, 70], [50, 86]], "stroke": "#37474f", "w": 3.5},
        {"t": "rect", "p": [34, 86, 32, 6], "radius": 3, "fill": "#37474f"}]},
    "speaker": {"parts": [
        {"t": "rect", "p": [22, 6, 56, 88], "radius": 8, "fill": "#455a64", "stroke": "#263238", "w": 2},
        {"t": "circle", "c": [50, 32], "r": 11, "fill": "#cfd8dc", "stroke": "#263238", "w": 1.5},
        {"t": "circle", "c": [50, 66], "r": 19, "fill": "#cfd8dc", "stroke": "#263238", "w": 1.5},
        {"t": "circle", "c": [50, 66], "r": 8, "fill": "#455a64"}]},
    "chip": {"parts": [
        {"t": "line", "pts": [[34, 16], [34, 28]], "stroke": "#b0bec5", "w": 3}, {"t": "line", "pts": [[50, 16], [50, 28]], "stroke": "#b0bec5", "w": 3},
        {"t": "line", "pts": [[66, 16], [66, 28]], "stroke": "#b0bec5", "w": 3}, {"t": "line", "pts": [[34, 72], [34, 84]], "stroke": "#b0bec5", "w": 3},
        {"t": "line", "pts": [[50, 72], [50, 84]], "stroke": "#b0bec5", "w": 3}, {"t": "line", "pts": [[66, 72], [66, 84]], "stroke": "#b0bec5", "w": 3},
        {"t": "line", "pts": [[16, 36], [28, 36]], "stroke": "#b0bec5", "w": 3}, {"t": "line", "pts": [[16, 64], [28, 64]], "stroke": "#b0bec5", "w": 3},
        {"t": "line", "pts": [[72, 36], [84, 36]], "stroke": "#b0bec5", "w": 3}, {"t": "line", "pts": [[72, 64], [84, 64]], "stroke": "#b0bec5", "w": 3},
        {"t": "rect", "p": [26, 26, 48, 48], "radius": 5, "fill": "#263238", "stroke": "#80cbc4", "w": 2},
        {"t": "rect", "p": [38, 38, 24, 24], "radius": 3, "fill": "#00897b"}]},
    "plus": {"parts": [{"t": "circle", "c": [50, 50], "r": 42, "fill": "#43a047", "stroke": "#1b5e20", "w": 2},
                       {"t": "rect", "p": [42, 22, 16, 56], "fill": "#ffffff"}, {"t": "rect", "p": [22, 42, 56, 16], "fill": "#ffffff"}]},
    "minus": {"parts": [{"t": "circle", "c": [50, 50], "r": 42, "fill": "#e53935", "stroke": "#7f1d1d", "w": 2},
                        {"t": "rect", "p": [22, 42, 56, 16], "fill": "#ffffff"}]},
    "arrow_right": {"parts": [{"t": "rect", "p": [5, 38, 55, 24], "fill": "#ffca28", "stroke": "#f57f17", "w": 1.5},
                              {"t": "poly", "pts": [[55, 18], [95, 50], [55, 82]], "fill": "#ffca28", "stroke": "#f57f17", "w": 1.5}]},
    "gear": _gear(),
    "lightbulb": {"parts": [
        {"t": "circle", "c": [50, 40], "r": 28, "fill": "#ffeb3b", "stroke": "#f9a825", "w": 2},
        {"t": "ellipse", "c": [41, 32], "rx": 6, "ry": 9, "fill": "#fff9c4"},
        {"t": "rect", "p": [38, 64, 24, 20], "radius": 4, "fill": "#90a4ae", "stroke": "#455a64", "w": 1.5},
        {"t": "line", "pts": [[40, 72], [60, 72]], "stroke": "#455a64", "w": 1.5}, {"t": "rect", "p": [42, 84, 16, 7], "radius": 3, "fill": "#455a64"}]},
    "magnifier": {"parts": [{"t": "line", "pts": [[66, 66], [90, 90]], "stroke": "#5d4037", "w": 8},
                            {"t": "circle", "c": [42, 42], "r": 30, "fill": "#bbdefb", "stroke": "#455a64", "w": 5},
                            {"t": "ellipse", "c": [32, 32], "rx": 7, "ry": 4, "fill": "#e3f2fd"}]},
    "phone": {"parts": [{"t": "rect", "p": [28, 4, 44, 92], "radius": 8, "fill": "#263238", "stroke": "#000000", "w": 1.5},
                        {"t": "rect", "p": [32, 14, 36, 66], "radius": 2, "fill": "#4fc3f7"},
                        {"t": "circle", "c": [50, 88], "r": 3.5, "fill": "#90a4ae"}]},
    "laptop": {"parts": [{"t": "rect", "p": [16, 18, 68, 46], "radius": 4, "fill": "#37474f", "stroke": "#263238", "w": 2},
                         {"t": "rect", "p": [21, 23, 58, 36], "fill": "#4fc3f7"},
                         {"t": "poly", "pts": [[6, 68], [94, 68], [86, 80], [14, 80]], "fill": "#b0bec5", "stroke": "#607d8b", "w": 1.5}]},
    "cloud": {"parts": [{"t": "circle", "c": [34, 56], "r": 20, "fill": "#eceff1"}, {"t": "circle", "c": [54, 42], "r": 26, "fill": "#eceff1"},
                        {"t": "circle", "c": [74, 58], "r": 18, "fill": "#eceff1"}, {"t": "rect", "p": [30, 56, 46, 20], "fill": "#eceff1"},
                        {"t": "line", "pts": [[20, 76], [86, 76]], "stroke": "#cfd8dc", "w": 1.2}]},
    "clock": {"parts": [{"t": "circle", "c": [50, 50], "r": 43, "fill": "#ffffff", "stroke": "#37474f", "w": 4},
                        {"t": "line", "pts": [[50, 50], [50, 22]], "stroke": "#263238", "w": 4}, {"t": "line", "pts": [[50, 50], [68, 58]], "stroke": "#e53935", "w": 3},
                        {"t": "circle", "c": [50, 50], "r": 4, "fill": "#263238"}]},
    "atom": {"parts": [{"t": "ellipse", "c": [50, 50], "rx": 44, "ry": 16, "stroke": "#42a5f5", "w": 2.5},
                       {"t": "poly", "pts": _arc(50, 50, 1, 0, 1, 2) + [[50, 50]], "fill": "#42a5f5"},
                       {"t": "line", "pts": [[50 + 44 * _m.cos(_m.radians(60 + 180 * i / 24)), 50 + 16 * _m.sin(_m.radians(60 + 180 * i / 24))] for i in range(25)], "stroke": "#ab47bc", "w": 2.5},
                       {"t": "circle", "c": [50, 50], "r": 9, "fill": "#ef5350", "stroke": "#b71c1c", "w": 1.5},
                       {"t": "circle", "c": [92, 50], "r": 4.5, "fill": "#42a5f5"}, {"t": "circle", "c": [20, 36], "r": 4.5, "fill": "#42a5f5"}]},
    "thermometer": {"parts": [{"t": "rect", "p": [40, 6, 20, 64], "radius": 10, "fill": "#eceff1", "stroke": "#607d8b", "w": 2.5},
                              {"t": "circle", "c": [50, 76], "r": 17, "fill": "#e53935", "stroke": "#607d8b", "w": 2.5},
                              {"t": "rect", "p": [46, 26, 8, 48], "fill": "#e53935"}]},
    "magnet": {"parts": [{"t": "poly", "pts": [[14, 14], [34, 14], [34, 56], [66, 56], [66, 14], [86, 14], [86, 62], [50, 94], [14, 62]], "fill": "#e53935", "stroke": "#7f1d1d", "w": 1.5},
                         {"t": "rect", "p": [14, 14, 20, 16], "fill": "#eceff1"}, {"t": "rect", "p": [66, 14, 20, 16], "fill": "#eceff1"}]},
    "heart": {"parts": [{"t": "circle", "c": [34, 36], "r": 22, "fill": "#e91e63"}, {"t": "circle", "c": [66, 36], "r": 22, "fill": "#e91e63"},
                        {"t": "poly", "pts": [[13, 47], [87, 47], [50, 90]], "fill": "#e91e63"}, {"t": "ellipse", "c": [28, 30], "rx": 5, "ry": 8, "fill": "#f8bbd0"}]},
    "person": {"parts": [{"t": "circle", "c": [50, 26], "r": 17, "fill": "#ffcc80", "stroke": "#8d6e63", "w": 1.5},
                         {"t": "rect", "p": [26, 46, 48, 46], "radius": 18, "fill": "#42a5f5", "stroke": "#1565c0", "w": 1.5}]},
    "eye": {"parts": [{"t": "ellipse", "c": [50, 50], "rx": 44, "ry": 26, "fill": "#ffffff", "stroke": "#37474f", "w": 3},
                      {"t": "circle", "c": [50, 50], "r": 17, "fill": "#29b6f6", "stroke": "#01579b", "w": 1.5}, {"t": "circle", "c": [50, 50], "r": 8, "fill": "#0d1b2a"},
                      {"t": "circle", "c": [44, 44], "r": 3, "fill": "#ffffff"}]},
    "lock": {"parts": [{"t": "line", "pts": _arc(50, 40, 20, 180, 360), "stroke": "#90a4ae", "w": 7},
                       {"t": "rect", "p": [24, 40, 52, 46], "radius": 7, "fill": "#ffb300", "stroke": "#e65100", "w": 2},
                       {"t": "circle", "c": [50, 60], "r": 6, "fill": "#5d4037"}, {"t": "rect", "p": [47, 62, 6, 14], "fill": "#5d4037"}]},
    "wifi": {"parts": [{"t": "line", "pts": _arc(50, 78, 62, 232, 308), "stroke": "#42a5f5", "w": 7},
                       {"t": "line", "pts": _arc(50, 78, 42, 232, 308), "stroke": "#42a5f5", "w": 7},
                       {"t": "line", "pts": _arc(50, 78, 22, 232, 308), "stroke": "#42a5f5", "w": 7},
                       {"t": "circle", "c": [50, 78], "r": 6, "fill": "#42a5f5"}]},
    "rocket": {"parts": [{"t": "poly", "pts": [[50, 4], [68, 30], [68, 70], [32, 70], [32, 30]], "fill": "#eceff1", "stroke": "#607d8b", "w": 2},
                         {"t": "poly", "pts": [[32, 48], [14, 74], [32, 70]], "fill": "#e53935"}, {"t": "poly", "pts": [[68, 48], [86, 74], [68, 70]], "fill": "#e53935"},
                         {"t": "circle", "c": [50, 40], "r": 8, "fill": "#4fc3f7", "stroke": "#01579b", "w": 1.5},
                         {"t": "poly", "pts": [[38, 70], [62, 70], [50, 96]], "fill": "#ff9800"}]},
    "book": {"parts": [{"t": "rect", "p": [8, 18, 42, 64], "radius": 3, "fill": "#42a5f5", "stroke": "#1565c0", "w": 2},
                       {"t": "rect", "p": [50, 18, 42, 64], "radius": 3, "fill": "#64b5f6", "stroke": "#1565c0", "w": 2},
                       {"t": "line", "pts": [[16, 34], [42, 34]], "stroke": "#e3f2fd", "w": 2}, {"t": "line", "pts": [[58, 34], [84, 34]], "stroke": "#e3f2fd", "w": 2}]},
})


# ---------------------------------------------------------------- cars, games, 3D, gadgets (made for this channel)
import math as _m


def _P(t, **k):
    d = {"t": t}
    d.update(k)
    return d


def _arc(cx, cy, rx, ry, a0, a1, n=14):
    return [[cx + rx * _m.cos(_m.radians(a0 + (a1 - a0) * i / n)), cy + ry * _m.sin(_m.radians(a0 + (a1 - a0) * i / n))]
            for i in range(n + 1)]


def _blades(cx, cy, r0, r1, n, fill, width=0.5):
    out = []
    for i in range(n):
        a = _m.radians(i * 360 / n)
        out.append(_P("poly", pts=[[cx + r0 * _m.cos(a - width), cy + r0 * _m.sin(a - width)],
                                   [cx + r1 * _m.cos(a - width * 0.25), cy + r1 * _m.sin(a - width * 0.25)],
                                   [cx + r1 * _m.cos(a + width * 0.9), cy + r1 * _m.sin(a + width * 0.9)],
                                   [cx + r0 * _m.cos(a + width * 0.3), cy + r0 * _m.sin(a + width * 0.3)]], fill=fill))
    return out


_keys = [_P("rect", p=[6, 34, 88, 40], radius=5, fill="#455a64", stroke="#263238", w=1.2)]
for _r in range(3):
    for _c in range(9 if _r < 2 else 7):
        _keys.append(_P("rect", p=[10 + _c * 9.2 + (4.6 if _r == 2 else 0), 38 + _r * 9, 7.4, 7], radius=1.5, fill="#eceff1"))
_keys.append(_P("rect", p=[26, 65, 48, 6], radius=2, fill="#eceff1"))

_pix = []
for _r in range(5):
    for _c in range(5):
        _v = (_r + _c) / 8.0
        _col = "#%02x%02x%02x" % (int(60 + 80 * _v), int(180 - 60 * _v), int(255 - 40 * _v))
        _pix.append(_P("rect", p=[6 + _c * 18.5, 6 + _r * 18.5, 16, 16], radius=2.5, fill=_col))

SEED.update({
 "car": {"parts": [
   _P("poly", pts=[[24, 48], [34, 28], [66, 28], [78, 48]], fill="#c62828", stroke="#7f1d1d", w=1.2),
   _P("rect", p=[6, 46, 88, 26], radius=9, fill="#e53935", stroke="#7f1d1d", w=1.5),
   _P("poly", pts=[[30, 46], [37, 33], [48, 33], [48, 46]], fill="#90caf9"),
   _P("poly", pts=[[52, 46], [52, 33], [63, 33], [72, 46]], fill="#90caf9"),
   _P("rect", p=[88, 52, 6, 6], radius=2, fill="#ffee58"),
   _P("circle", c=[27, 72], r=12, fill="#263238", stroke="#000000", w=1), _P("circle", c=[27, 72], r=5.5, fill="#b0bec5"),
   _P("circle", c=[73, 72], r=12, fill="#263238", stroke="#000000", w=1), _P("circle", c=[73, 72], r=5.5, fill="#b0bec5")]},
 "tyre": {"parts": [
   _P("circle", c=[50, 50], r=44, fill="#263238", stroke="#000000", w=1.2),
   _P("circle", c=[50, 50], r=34, fill="#37474f"),
   _P("circle", c=[50, 50], r=23, fill="#cfd8dc", stroke="#90a4ae", w=1.2),
   *[_P("line", pts=[[50 + 7 * _m.cos(_m.radians(a)), 50 + 7 * _m.sin(_m.radians(a))],
                     [50 + 22 * _m.cos(_m.radians(a)), 50 + 22 * _m.sin(_m.radians(a))]], stroke="#78909c", w=3) for a in range(0, 360, 72)],
   _P("circle", c=[50, 50], r=6, fill="#546e7a")]},
 "steering_wheel": {"parts": [
   _P("circle", c=[50, 50], r=42, stroke="#263238", w=8),
   _P("line", pts=[[10, 52], [40, 56]], stroke="#37474f", w=6), _P("line", pts=[[90, 52], [60, 56]], stroke="#37474f", w=6),
   _P("line", pts=[[50, 58], [50, 90]], stroke="#37474f", w=7),
   _P("circle", c=[50, 54], r=12, fill="#546e7a", stroke="#263238", w=2)]},
 "engine": {"parts": [
   *[_P("rect", p=[20 + i * 15, 14, 10, 18], radius=2, fill="#b0bec5", stroke="#546e7a", w=1) for i in range(4)],
   _P("rect", p=[14, 30, 66, 12], radius=2, fill="#546e7a", stroke="#37474f", w=1.2),
   _P("rect", p=[10, 40, 74, 40], radius=4, fill="#78909c", stroke="#37474f", w=1.5),
   _P("rect", p=[20, 52, 54, 10], radius=2, fill="#455a64"),
   _P("circle", c=[88, 62], r=11, fill="#ffb300", stroke="#e65100", w=1.5), _P("circle", c=[88, 62], r=4, fill="#e65100")]},
 "piston": {"parts": [
   _P("rect", p=[24, 8, 52, 62], radius=3, fill="#cfd8dc", stroke="#78909c", w=1.5),
   _P("rect", p=[27, 30, 46, 22], radius=3, fill="#78909c", stroke="#37474f", w=1.2),
   _P("line", pts=[[28, 38], [72, 38]], stroke="#263238", w=1.2), _P("line", pts=[[28, 44], [72, 44]], stroke="#263238", w=1.2),
   _P("line", pts=[[50, 52], [58, 84]], stroke="#455a64", w=6),
   _P("circle", c=[58, 86], r=9, fill="#ffb300", stroke="#e65100", w=1.5)]},
 "turbo": {"parts": [
   _P("rect", p=[58, 8, 34, 18], radius=4, fill="#90a4ae", stroke="#37474f", w=1.5),
   _P("circle", c=[44, 54], r=38, fill="#90a4ae", stroke="#37474f", w=2),
   _P("circle", c=[44, 54], r=26, fill="#37474f"),
   *_blades(44, 54, 6, 25, 6, "#ffb300"),
   _P("circle", c=[44, 54], r=6, fill="#eceff1", stroke="#546e7a", w=1)]},
 "brake_disc": {"parts": [
   _P("circle", c=[50, 50], r=44, fill="#b0bec5", stroke="#546e7a", w=2),
   *[_P("circle", c=[50 + 30 * _m.cos(_m.radians(a)), 50 + 30 * _m.sin(_m.radians(a))], r=3.6, fill="#455a64") for a in range(0, 360, 30)],
   _P("circle", c=[50, 50], r=16, fill="#78909c", stroke="#37474f", w=1.5),
   _P("rect", p=[72, 28, 24, 44], radius=5, fill="#e53935", stroke="#7f1d1d", w=1.5)]},
 "spark_plug": {"parts": [
   _P("rect", p=[44, 4, 12, 10], radius=2, fill="#eceff1", stroke="#546e7a", w=1),
   _P("rect", p=[39, 14, 22, 34], radius=4, fill="#fafafa", stroke="#90a4ae", w=1.5),
   _P("rect", p=[33, 48, 34, 14], radius=2, fill="#90a4ae", stroke="#546e7a", w=1.2),
   _P("rect", p=[41, 62, 18, 20], fill="#607d8b", stroke="#37474f", w=1),
   _P("line", pts=[[50, 82], [50, 90], [60, 90]], stroke="#37474f", w=2.5),
   _P("poly", pts=[[56, 80], [48, 92], [54, 92], [50, 100], [64, 86], [57, 86]], fill="#ffd600")]},
 "speedometer": {"parts": [
   _P("circle", c=[50, 50], r=44, fill="#263238", stroke="#90a4ae", w=3),
   *[_P("line", pts=[[50 + 34 * _m.cos(_m.radians(a)), 50 + 34 * _m.sin(_m.radians(a))],
                     [50 + 40 * _m.cos(_m.radians(a)), 50 + 40 * _m.sin(_m.radians(a))]], stroke="#eceff1", w=2) for a in range(135, 406, 30)],
   _P("poly", pts=[[78, 26], [82, 30], [52, 53], [48, 49]], fill="#ef5350"),
   _P("circle", c=[50, 51], r=6, fill="#eceff1")]},
 "road": {"parts": [
   _P("poly", pts=[[36, 4], [64, 4], [98, 96], [2, 96]], fill="#455a64", stroke="#263238", w=1.5),
   _P("rect", p=[48, 8, 4, 10], fill="#ffd54f"), _P("rect", p=[47.5, 26, 5, 14], fill="#ffd54f"),
   _P("rect", p=[47, 50, 6, 18], fill="#ffd54f"), _P("rect", p=[46, 78, 8, 16], fill="#ffd54f")]},
 "controller": {"parts": [
   _P("circle", c=[24, 62], r=17, fill="#37474f", stroke="#1c2529", w=1.5), _P("circle", c=[76, 62], r=17, fill="#37474f", stroke="#1c2529", w=1.5),
   _P("rect", p=[10, 32, 80, 36], radius=16, fill="#455a64", stroke="#1c2529", w=1.5),
   _P("rect", p=[21, 47, 18, 6], radius=1, fill="#eceff1"), _P("rect", p=[27, 41, 6, 18], radius=1, fill="#eceff1"),
   _P("circle", c=[70, 42], r=4, fill="#66bb6a"), _P("circle", c=[78, 49], r=4, fill="#ef5350"),
   _P("circle", c=[62, 49], r=4, fill="#42a5f5"), _P("circle", c=[70, 56], r=4, fill="#ffee58"),
   _P("circle", c=[40, 63], r=6.5, fill="#263238", stroke="#90a4ae", w=1), _P("circle", c=[60, 63], r=6.5, fill="#263238", stroke="#90a4ae", w=1)]},
 "gpu": {"parts": [
   _P("rect", p=[4, 32, 6, 36], fill="#b0bec5", stroke="#546e7a", w=1),
   _P("rect", p=[8, 28, 88, 44], radius=4, fill="#263238", stroke="#0b1114", w=1.5),
   _P("circle", c=[32, 50], r=16, fill="#37474f", stroke="#76ff03", w=1.5), *_blades(32, 50, 3, 14, 7, "#78909c"),
   _P("circle", c=[70, 50], r=16, fill="#37474f", stroke="#76ff03", w=1.5), *_blades(70, 50, 3, 14, 7, "#78909c"),
   _P("rect", p=[18, 72, 62, 6], fill="#ffd54f")]},
 "monitor": {"parts": [
   _P("rect", p=[6, 10, 88, 60], radius=5, fill="#263238", stroke="#0b1114", w=1.5),
   _P("rect", p=[11, 15, 78, 50], radius=2, fill="#1e88e5"),
   _P("poly", pts=[[11, 15], [52, 15], [30, 65], [11, 65]], fill="#42a5f5"),
   _P("rect", p=[44, 70, 12, 14], fill="#607d8b"), _P("rect", p=[28, 83, 44, 7], radius=3, fill="#78909c", stroke="#455a64", w=1)]},
 "keyboard": {"parts": _keys},
 "mouse": {"parts": [
   _P("ellipse", c=[50, 54], rx=28, ry=40, fill="#cfd8dc", stroke="#546e7a", w=2),
   _P("line", pts=[[22, 44], [78, 44]], stroke="#78909c", w=1.5), _P("line", pts=[[50, 14], [50, 44]], stroke="#78909c", w=1.5),
   _P("rect", p=[46.5, 20, 7, 14], radius=3, fill="#ef5350", stroke="#b71c1c", w=1)]},
 "router": {"parts": [
   _P("rect", p=[16, 14, 5, 44], radius=2, fill="#263238"), _P("rect", p=[79, 14, 5, 44], radius=2, fill="#263238"),
   _P("rect", p=[6, 54, 88, 28], radius=7, fill="#37474f", stroke="#1c2529", w=1.5),
   _P("circle", c=[24, 68], r=3.5, fill="#76ff03"), _P("circle", c=[36, 68], r=3.5, fill="#76ff03"), _P("circle", c=[48, 68], r=3.5, fill="#ffee58"),
   _P("rect", p=[62, 64, 26, 8], radius=2, fill="#263238")]},
 "server": {"parts": [
   *[x for i in range(3) for x in (
       _P("rect", p=[14, 8 + i * 29, 72, 24], radius=3, fill="#455a64", stroke="#1c2529", w=1.5),
       _P("circle", c=[26, 20 + i * 29], r=3.2, fill="#76ff03"),
       _P("rect", p=[40, 16 + i * 29, 38, 3], radius=1, fill="#263238"), _P("rect", p=[40, 22 + i * 29, 38, 3], radius=1, fill="#263238"))]]},
 "headphones": {"parts": [
   _P("line", pts=_arc(50, 54, 34, 42, 180, 360), stroke="#37474f", w=6),
   _P("rect", p=[10, 52, 20, 34], radius=8, fill="#ef5350", stroke="#7f1d1d", w=1.5),
   _P("rect", p=[70, 52, 20, 34], radius=8, fill="#ef5350", stroke="#7f1d1d", w=1.5),
   _P("rect", p=[14, 58, 8, 22], radius=3, fill="#263238"), _P("rect", p=[78, 58, 8, 22], radius=3, fill="#263238")]},
 "cube_3d": {"parts": [
   _P("poly", pts=[[50, 8], [90, 29], [50, 50], [10, 29]], fill="#90caf9", stroke="#ffffff", w=1.5),
   _P("poly", pts=[[10, 29], [50, 50], [50, 94], [10, 72]], fill="#1e88e5", stroke="#ffffff", w=1.5),
   _P("poly", pts=[[90, 29], [50, 50], [50, 94], [90, 72]], fill="#1565c0", stroke="#ffffff", w=1.5)]},
 "wireframe_sphere": {"parts": [
   _P("circle", c=[50, 50], r=42, stroke="#4dd0e1", w=2),
   _P("ellipse", c=[50, 50], rx=42, ry=13, stroke="#4dd0e1", w=1.6), _P("ellipse", c=[50, 50], rx=42, ry=28, stroke="#4dd0e1", w=1.2),
   _P("ellipse", c=[50, 50], rx=13, ry=42, stroke="#4dd0e1", w=1.6), _P("ellipse", c=[50, 50], rx=28, ry=42, stroke="#4dd0e1", w=1.2),
   _P("line", pts=[[8, 50], [92, 50]], stroke="#4dd0e1", w=1.2), _P("line", pts=[[50, 8], [50, 92]], stroke="#4dd0e1", w=1.2)]},
 "pixel_grid": {"parts": _pix},
 "crosshair": {"parts": [
   _P("circle", c=[50, 50], r=30, stroke="#ef5350", w=3.5),
   _P("line", pts=[[50, 6], [50, 34]], stroke="#ef5350", w=3.5), _P("line", pts=[[50, 66], [50, 94]], stroke="#ef5350", w=3.5),
   _P("line", pts=[[6, 50], [34, 50]], stroke="#ef5350", w=3.5), _P("line", pts=[[66, 50], [94, 50]], stroke="#ef5350", w=3.5),
   _P("circle", c=[50, 50], r=3.5, fill="#ef5350")]},
 "signal_bars": {"parts": [
   _P("rect", p=[10, 64, 14, 26], radius=3, fill="#66bb6a"), _P("rect", p=[30, 48, 14, 42], radius=3, fill="#66bb6a"),
   _P("rect", p=[50, 30, 14, 60], radius=3, fill="#66bb6a"), _P("rect", p=[70, 10, 14, 80], radius=3, fill="#a5d6a7")]},
 "ssd": {"parts": [
   _P("rect", p=[8, 24, 84, 50], radius=6, fill="#455a64", stroke="#1c2529", w=1.5),
   _P("rect", p=[14, 30, 40, 24], radius=2, fill="#eceff1"), _P("rect", p=[60, 30, 26, 10], radius=2, fill="#263238"),
   _P("rect", p=[60, 44, 26, 10], radius=2, fill="#263238"), _P("rect", p=[20, 60, 60, 6], fill="#ffd54f")]},
 "usb_cable": {"parts": [
   _P("line", pts=[[10, 78], [22, 64], [38, 70], [52, 50], [60, 46]], stroke="#263238", w=5),
   _P("rect", p=[58, 36, 34, 20], radius=3, fill="#b0bec5", stroke="#546e7a", w=1.5),
   _P("rect", p=[66, 41, 20, 10], fill="#263238"), _P("circle", c=[10, 80], r=6, fill="#263238")]},
 "charger": {"parts": [
   _P("rect", p=[36, 4, 6, 16], fill="#b0bec5"), _P("rect", p=[58, 4, 6, 16], fill="#b0bec5"),
   _P("rect", p=[26, 18, 48, 56], radius=8, fill="#eceff1", stroke="#78909c", w=2),
   _P("poly", pts=[[54, 28], [38, 50], [49, 50], [45, 66], [62, 42], [51, 42]], fill="#ffd600", stroke="#f9a825", w=1),
   _P("line", pts=[[50, 74], [50, 96]], stroke="#37474f", w=4)]},
 "cpu_fan": {"parts": [
   _P("circle", c=[50, 50], r=44, fill="#263238", stroke="#76ff03", w=2),
   *_blades(50, 50, 8, 36, 7, "#78909c", 0.45),
   _P("circle", c=[50, 50], r=9, fill="#eceff1", stroke="#546e7a", w=1.5)]},
 "vr_headset": {"parts": [
   _P("line", pts=[[8, 46], [8, 60]], stroke="#546e7a", w=5), _P("line", pts=[[92, 46], [92, 60]], stroke="#546e7a", w=5),
   _P("rect", p=[8, 28, 84, 44], radius=14, fill="#37474f", stroke="#1c2529", w=1.5),
   _P("circle", c=[33, 50], r=13, fill="#0d47a1", stroke="#90caf9", w=2), _P("circle", c=[67, 50], r=13, fill="#0d47a1", stroke="#90caf9", w=2),
   _P("poly", pts=[[44, 72], [56, 72], [52, 62], [48, 62]], fill="#263238")]},
 "drone": {"parts": [
   _P("line", pts=[[50, 50], [18, 30]], stroke="#37474f", w=3), _P("line", pts=[[50, 50], [82, 30]], stroke="#37474f", w=3),
   _P("line", pts=[[50, 50], [18, 70]], stroke="#37474f", w=3), _P("line", pts=[[50, 50], [82, 70]], stroke="#37474f", w=3),
   *[_P("ellipse", c=[x, y], rx=14, ry=4, fill="#90a4ae", stroke="#455a64", w=1) for x, y in ((18, 26), (82, 26), (18, 66), (82, 66))],
   _P("rect", p=[36, 42, 28, 16], radius=6, fill="#455a64", stroke="#1c2529", w=1.5), _P("circle", c=[50, 61], r=4, fill="#263238")]},
 "camera": {"parts": [
   _P("rect", p=[34, 22, 22, 10], radius=3, fill="#546e7a"),
   _P("rect", p=[8, 30, 84, 54], radius=9, fill="#455a64", stroke="#1c2529", w=1.5),
   _P("circle", c=[50, 57], r=20, fill="#263238", stroke="#90a4ae", w=2), _P("circle", c=[50, 57], r=11, fill="#5c6bc0"),
   _P("circle", c=[45, 52], r=3, fill="#c5cae9"), _P("rect", p=[74, 36, 12, 7], radius=2, fill="#ffee58")]},
 "flame": {"parts": [
   _P("poly", pts=[[50, 4], [70, 30], [82, 56], [74, 82], [50, 96], [26, 82], [18, 56], [30, 40], [38, 52], [42, 26]], fill="#ff7043", stroke="#d84315", w=1.5),
   _P("poly", pts=[[50, 44], [64, 64], [60, 84], [50, 92], [40, 84], [36, 64]], fill="#ffd54f")]},
 "shield": {"parts": [
   _P("poly", pts=[[50, 6], [90, 20], [86, 58], [50, 94], [14, 58], [10, 20]], fill="#42a5f5", stroke="#0d47a1", w=2),
   _P("line", pts=[[32, 50], [46, 64], [70, 36]], stroke="#ffffff", w=8)]},
 "play_button": {"parts": [
   _P("rect", p=[6, 20, 88, 60], radius=18, fill="#e53935", stroke="#7f1d1d", w=1.5),
   _P("poly", pts=[[40, 34], [40, 66], [68, 50]], fill="#ffffff")]},
 "bar_chart": {"parts": [
   _P("rect", p=[12, 56, 16, 34], radius=2, fill="#ffb74d"), _P("rect", p=[34, 36, 16, 54], radius=2, fill="#4fc3f7"),
   _P("rect", p=[56, 22, 16, 68], radius=2, fill="#81c784"), _P("rect", p=[78, 8, 14, 82], radius=2, fill="#ba68c8"),
   _P("line", pts=[[6, 92], [96, 92]], stroke="#eceff1", w=2)]},
 "ram": {"parts": [
   _P("rect", p=[4, 28, 92, 40], radius=3, fill="#2e7d32", stroke="#1b5e20", w=1.5),
   *[_P("rect", p=[12 + i * 21, 34, 15, 20], radius=2, fill="#263238") for i in range(4)],
   *[_P("rect", p=[8 + i * 6.8, 68, 4, 10], fill="#ffd54f") for i in range(13)]]},
})


# Ramayana cast and props (characters, places, weapons) - see ramayana_seed.py
try:
    from ramayana_seed import RAMAYANA as _RAMA
    SEED.update(_RAMA)
except Exception:  # noqa: BLE001  (never break the bots over decoration)
    pass
