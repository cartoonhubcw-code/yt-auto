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
