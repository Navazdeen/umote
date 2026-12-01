"""Insulating tray between the copper-tape board's copper side and the battery.

v7.2.6 (2026-11-26, user): "flush fit against all the walls, so it won't move freely", and "a shell
where four sides touch the button board".
  - The floor (0.8) fills the case's cavity under the board: the side walls (in_w), the key-side cross
    wall's faces (y_key_start) and the end block (end_block_y), FIT 0.2 a side, so it can't slide.
  - A 1.5 rim round all four edges of the board stands on the floor and touches the board's underside:
    on the bare 1.6 rim band (8.3) and, where a trace crosses the band, on the copper tape (7.85).
    It stays 0.6 in from the edges (the long edges' 0.5 chamfers and the hooks' 0.5 bite), it's cut
    round the 4 clip hooks, and it's kept off the solder joints (JOINT_R round each hole).
  - v7.2.8: a notch at each key-side corner, outside the board (2.6 x 1.9), for the wires from the collar.
  - Windows through it for the copper-side 1206 parts (C1, C2, R4 to R7) and the J5 wire pads; the J5
    slot runs out through the rim and the floor to the end block, so the wires get out.
v7.2.4 was a flat floating sheet; v7.2 a ribbed tray with thin ribs (the user didn't want those back).

Heights (case z; the user's battery is 4.2, the case models 5.0):
  board underside (rim band) bb_z0 8.3; trace tops 7.9 + 0.05 tape = 7.85
  floor top = trace tops - JOINT_H = 7.35, floor bottom 6.55
  battery top: deck 2.0 + 0.2 tape + 4.2 = 6.4, so 0.15 clear (v7.2.6: the key plate's deck came up
  from 1.65 to take out the 0.5 of slop; params.scad's ins_floor and batt_gap).
The STL is in case coordinates moved to the origin (no mirror): print it as it comes out, floor on the
bed, rim up, no supports. Fit it rim down onto the clipped-in board (shell face down), then the battery.

Usage: make_insulator_stl.py [out_dir]     writes button_board_insulator.stl (run make_stl.py first)
"""
import json, os, pickle, sys
import numpy as np, trimesh
from shapely.geometry import MultiPoint, Point, box
from shapely.ops import unary_union
from shapely import affinity
import board as B
from make_stl_common import extrude

OUT = sys.argv[1] if len(sys.argv) > 1 else "stl"
P = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "case", "stl_v7", "params.json")))
BB_Z0, BOARD_TOP, TAPE = P["bb_z0"], 2.0, 0.05     # board underside (rim band); make_stl.py's TOP; copper tape
SEAT, BATT_TAPE, BATT = P["seat_z"], 0.2, P["batt"][2]   # key plate deck (0.70 since v7.2.9), tape, the user's 4.2 battery
PLATE_T = 0.8                                      # floor: 4 layers of 0.2
JOINT_H, MIN_CLEAR = 0.5, 0.1                      # solder joints and flush-cut legs below the trace tops; to the battery
FIT = 0.2                                          # a side, to the case walls (0.25 is v7's sliding fit: this is snug)
RIM_IN, RIM_W = 0.6, 1.5                           # rim: in from the board's edge, width
COPPER_KEEP = 0.4                                  # the rim drops to the tape where copper is within this
JOINT_R = 1.5                                      # rim keeps off each hole's joint
HOOK_KEEP = 0.7                                    # rim cut this far round each clip hook (y), and from x = bb_w/2 - 1.5
WIN_MARGIN = 0.8
CORNER_R = 0.5
os.makedirs(OUT, exist_ok=True)
res = pickle.load(open("best.pkl", "rb"))
parts = B.build(res["assign"], res["layout"])
assert (B.BOARD_W, B.BOARD_H) == (P["bb_w"], P["bb_l"])

tape = BB_Z0 - BOARD_TOP + 1.6 - TAPE              # 7.85
floor_top = tape - JOINT_H
z0 = floor_top - PLATE_T
clear = z0 - (SEAT + BATT_TAPE + BATT)
assert clear >= MIN_CLEAR, f"floor to battery {clear:.2f}"
assert abs(z0 - P["ins_floor"]) < 1e-6, "params.scad's ins_floor is this floor's underside"

# everything in case (x, y): board (bx, by) -> (bb_w/2 - bx, bb_y0 + by); the copper board's print frame (px, py) -> (px - bb_w/2, bb_y0 + bb_l - py)
hw, y0 = P["bb_w"] / 2, P["bb_y0"]
board_to_case = lambda g: affinity.translate(affinity.scale(g, xfact=-1, origin=(0, 0)), hw, y0)
print_to_case = lambda g: affinity.translate(affinity.scale(g, yfact=-1, origin=(0, 0)), -hw, y0 + P["bb_l"])

wins = []
for pt in parts:
    if pt.kind in ("R_1206", "C_1206"):
        pts = [(p.x + sx * p.w / 2, p.y + sy * p.h / 2) for p in pt.pads for sx in (-1, 1) for sy in (-1, 1)]
        wins.append(MultiPoint(pts).convex_hull.buffer(WIN_MARGIN, 16))
    if pt.kind == "HDR_1x10":                      # J5 wire pads: a slot out through the rim and the floor to the end block
        xs = [p.x for p in pt.pads]
        wins.append(box(min(xs) - 1.6, pt.y - 1.8, max(xs) + 1.6, B.BOARD_H + 5))
windows = board_to_case(unary_union(wins).buffer(1.0, 16).buffer(-1.0, 16))   # windows closer than 2.0 merge
joints = board_to_case(unary_union([Point(p.x, p.y).buffer(JOINT_R, 24) for pt in parts for p in pt.pads if p.drill]))

# floor: the cavity under the board, FIT in from its walls
in_hw = P["W"] / 2 - P["wall"]
cav = box(-in_hw + FIT, P["y_key_start"] + FIT, in_hw - FIT, P["end_block_y"] - FIT)
# v7.2.8: notches at the two key-side corners, outside the board, where the wires from the collar climb
# to the board's edge (case/fit_check_v7.py: 1.6 wires at y_key_start + 1.5, x +-22.4)
WIRE_Y = P["y_key_start"] + 1.5 + 0.8 + 0.5
notches = unary_union([box(sx * hw, P["y_key_start"], sx * (in_hw + 1), WIRE_Y).envelope for sx in (-1, 1)])
floor2d = cav.buffer(-CORNER_R, join_style=2).buffer(CORNER_R, 16).difference(windows).difference(notches)

# rim: a band round the board's edges, touching its underside
edge = box(-hw, y0, hw, y0 + P["bb_l"])
band = edge.buffer(-RIM_IN, join_style=2).difference(edge.buffer(-RIM_IN - RIM_W, join_style=2))
hooks = unary_union([box(sx * (hw - 1.5), y - P["clip_w"] / 2 - HOOK_KEEP, sx * (in_hw + 1), y + P["clip_w"] / 2 + HOOK_KEEP)
                     for y in P["clip_y"] for sx in (-1, 1)])
hooks = unary_union([h.envelope for h in getattr(hooks, "geoms", [hooks])])
rim = band.difference(hooks).difference(joints).difference(windows.buffer(0.3))
# drop round slivers the cuts leave (under 1.0 wide)
rim = rim.buffer(-0.5).buffer(0.5, join_style=2).intersection(rim)
rim = unary_union([g for g in getattr(rim, "geoms", [rim]) if g.area >= 2.0])
cb = trimesh.load(os.path.join(OUT, "button_board_print.stl"))
s = cb.section([0, 0, 1], [0, 0, BOARD_TOP - 0.05])
copper = print_to_case(unary_union(list(s.to_2D(to_2D=np.eye(4))[0].polygons_full)))   # the traces (z 1.6 -> 2.0 in the print frame)
high = rim.difference(copper.buffer(COPPER_KEEP, 16))
high = high.buffer(-0.4).buffer(0.4, join_style=2).intersection(high)   # no raised strip under 0.8 wide
high = unary_union([g for g in getattr(high, "geoms", [high]) if g.area >= 1.0])
low = rim.difference(high)

e = 0.01
body = [extrude(floor2d, PLATE_T, z0),
        extrude(rim, tape - floor_top + e, floor_top - e)]
if not high.is_empty:
    body.append(extrude(high, BB_Z0 - tape + e, tape - e))
tray = trimesh.boolean.union(body, engine="manifold")
assert tray.is_watertight and tray.body_count == 1

thin = floor2d.difference(floor2d.buffer(-1.0).buffer(1.0))     # no floor strip narrower than 2.0
thin = [g for g in getattr(thin, "geoms", [thin]) if g.area > 0.3]   # (corner crumbs, up to 0.21, aren't strips)
assert not thin, f"thin floor strips at {[np.round(g.bounds, 1).tolist() for g in thin]}"

ORIGIN = (-in_hw + FIT, P["y_key_start"] + FIT, z0)               # case point at the STL's origin
tray.apply_translation([-ORIGIN[0], -ORIGIN[1], -ORIGIN[2]])
tray.export(f"{OUT}/button_board_insulator.stl")
print(f"button_board_insulator.stl: watertight {tray.is_watertight}, bodies {tray.body_count}, "
      f"size {np.round(tray.extents, 2).tolist()}, origin at case {np.round(ORIGIN, 2).tolist()}, "
      f"rim {rim.area:.0f} mm2 ({high.area:.0f} at {BB_Z0}, {low.area:.0f} on the tape at {tape:.2f}), "
      f"windows {len(getattr(windows, 'geoms', [windows]))}, {clear:.2f} clear of a {BATT} battery")
