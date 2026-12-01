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
