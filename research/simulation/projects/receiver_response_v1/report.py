import csv
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parent
SIM = OUT.parents[1]
HULL_RESULTS = SIM.parent / "01_vessel_background/results"
DISTANCE_Y = 20
EPSILON_0 = 8.8541878128e-12
RADIUS = 1e-3
K = 6 * math.pi * EPSILON_0 * RADIUS**2


def write(name, columns, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(columns)
        w.writerows(rows)


def read_log():
    lines = []
    for name in ("hull_stdout.log", "lab_stdout.log"):
        batch = (OUT / name).read_text(encoding="utf-8-sig").splitlines()
        if "RECEIVER_FIELDS_DONE" not in batch:
            raise RuntimeError(f"{name} did not finish all cases")
        lines.extend(batch)
    values = {}
    for line in lines:
        if not line.startswith("RX,"):
            continue
        _, key, *numbers = next(csv.reader([line]))
        x, y, z, *e = map(float, numbers)
        vector = [complex(a, b) for a, b in zip(e[:3], e[3:])]
        b = [K * component for component in vector]
        values.setdefault(key, []).append((x, y, z, b))
    return values


def norm(b):
    return math.sqrt(sum(abs(v)**2 for v in b))


values = read_log()
depths = (10, 15, 20, 25, 30, 40)
heights = (0.5, 1, 2, 4, 8, 12)
wide = {}
for d in depths:
    indexed = {round(z, 5): b for _, _, z, b in values[f"hull_wide_{d}"]}
    assert set(indexed) == set(heights), indexed
    wide[d] = indexed
write("generic_hull_charge.csv",
      ("depth_m", "height_m", "cross_track_offset_m", "b_x_C_per_A", "b_y_C_per_A",
       "b_z_C_per_A", "b_norm_C_per_A"),
      [(d, h, DISTANCE_Y, *(v.real for v in wide[d][h]), norm(wide[d][h]))
       for d in depths for h in heights])

fine = {round(z, 5): b for _, _, z, b in values["hull_fine_20"]}
check = [(h, norm(fine[h]), norm(wide[20][h]),
          abs(norm(wide[20][h]) / norm(fine[h]) - 1)) for h in heights]
write("hull_domain_check.csv", ("height_m", "R500_C_per_A", "R750_C_per_A", "relative_change"), check)
with (HULL_RESULTS / "convergence.csv").open(encoding="utf-8-sig") as f:
    mesh_check = next(float(r["vector_relative_error"]) for r in csv.DictReader(f)
                      if r["check"] == "mesh" and r["medium"] == "air" and r["sampling"] == "side"
                      and abs(float(r["y_m"])-20) < 1e-5 and abs(float(r["z_m"])-1) < 1e-5)
write("hull_baseline_mesh_check.csv", ("depth_m","height_m","cross_track_offset_m","relative_vector_change"),
      [(20,1,DISTANCE_Y,mesh_check)])

sphere = []
for line in (OUT / "sphere_final_stdout.log").read_text(encoding="utf-8-sig").splitlines():
    if line.startswith("SPHERE,"):
        _, size, b, net, exact = next(csv.reader([line]))
        b, net, exact = map(float, (b, net, exact))
        sphere.append((size, b, net, exact, abs(b/exact-1)))
assert len(sphere) == 2 and sphere[-1][-1] < 0.05
write("uniform_sphere_check.csv",
      ("maximum_surface_element_size", "b_COMSOL_C", "net_charge_C", "b_analytic_C", "relative_error"), sphere)

with (SIM / "projects/lab_cathodic/rectangular_tank_v2/comparison.csv").open(encoding="utf-8-sig") as f:
    old = {r["source"]: float(r["field_2m_V_per_m"]) for r in csv.DictReader(f)}
pump = next(v for k, v in old.items() if "30 Hz" in k)
cp = next(v for k, v in old.items() if "20 V" in k)

lab = [
    ("Pump", "30 Hz cable differential, V13, 131.6 V RMS phase", 2.0, 0.5, "C RMS", K*pump),
    ("Electrochemical", "Rectangular tank, balanced 20 V nominal, near-static", 2.0, 0.5, "C", K*cp),
]
for group, key, desc, d in [
    ("Freshwater tower", "tower_needle_unit", "Needle-plate, 1 Hz, 1 V prescribed differential", 2),
    ("Freshwater tower", "tower_proxy", "Battery casing, 1 Hz, 1 V hypothetical internal pair", 2),
    ("Air calibration", "tabletop_proxy", "Battery casing, 1 Hz, 1 V hypothetical internal pair", 1.6),
    ("Air calibration", "tabletop_proxy_far", "Same hypothetical pair, 1 Hz, far point", 4),
]:
    assert len(values[key]) == 1
    _, _, z, b = values[key][0]
    lab.append((group, desc, d, round(z, 6), "C per V differential", norm(b)))
write("lab_charge_comparison.csv",
      ("scene", "excitation", "distance_m", "height_m", "b_unit", "b_norm"), lab)

fig, ax = plt.subplots(1, 2, figsize=(11, 4.1), layout="constrained")
colors = ["#146D73", "#46628C", "#AF6F36"]
for color, h in zip(colors, (1, 4, 12)):
    ax[0].semilogy(depths, [norm(wide[d][h]) for d in depths], "o-", color=color, label=f"h = {h} m")
for color, d in zip(colors, (10, 20, 40)):
    ax[1].semilogy(heights, [norm(wide[d][h]) for h in heights], "o-", color=color, label=f"d = {d} m")
for a, title, x in zip(ax, ("Depth sweep", "Receiver height sweep"),
                       ("Generic source depth d (m)", "Receiver height above water h (m)")):
    a.set(title=title, xlabel=x, ylabel="Virtual-sphere charge contrast (C/A)")
    a.grid(alpha=.22, which="both")
    a.legend(frameon=False)
fig.suptitle("Generic prescribed-current source | 1 mm sphere | fixed cross-track coordinate")
fig.savefig(OUT / "generic_hull_receiver_curves.png", dpi=200)
print("K", K, "domain check", check, "baseline mesh", mesh_check)
print("Sphere check", sphere, "relative mesh change", abs(sphere[1][1]/sphere[0][1]-1))
print("hull", {d: (norm(wide[d][1]), norm(wide[d][12])) for d in depths})
print(*lab, sep="\n")
