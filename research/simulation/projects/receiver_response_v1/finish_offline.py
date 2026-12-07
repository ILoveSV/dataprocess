"""Audit reference meshes and apply a local-peak estimator to archival records."""
import csv
import math
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
DATA = ROOT / "analysis/battery_haishi_20261125"
NOMINAL = ((1, 2.8), (5.5, 7.7), (10.5, 12.3))
GROUPS = {
    ("TC1", "TC1/右前方/1.6m/8v/β0-未密封"): "tc1_right_8",
    ("TC1", "TC1/右前方/1.6m/16v/β0-未密封"): "tc1_right_16",
    ("TC2", "右前方/TC2/8V-1.6m"): "tc2_right_8",
    ("TC2", "右前方/TC2/16V/1.6m/β-0"): "tc2_right_16",
    ("TC2", "左前方/8V-1.6m-β-0"): "tc2_left_8",
    ("TC2", "左前方/16V-1.6m/β-0"): "tc2_left_16",
    ("TC1", "TC1/左前方/4m/β0-未密封/8v"): "tc1_far_8",
    ("TC2", "右前方/TC2/8V-4m/β-0"): "tc2_far_8",
    ("TC1", "TC1/左前方/4m/β0-未密封/背景"): "tc1_far_blank",
    ("TC2", "右前方/TC2/16V/4m/β-0/空白背景"): "tc2_far_blank_nonmatched",
}


def read(name):
    with name.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(name, fields, rows):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def model_charges(name):
    lines = (OUT / name).read_text(encoding="utf-8-sig").splitlines()
    if "RECEIVER_FIELDS_DONE" not in lines:
        raise RuntimeError(f"{name} did not finish all cases")
    k = 6 * math.pi * 8.8541878128e-12 * (1e-3)**2
    charges = {}
    for line in lines:
        if line.startswith("RX,"):
            _, label, *numbers = next(csv.reader([line]))
            xyz = tuple(map(float, numbers[:3]))
            charges[label] = (xyz, k * math.hypot(*map(float, numbers[3:])))
    return charges


base, fine = map(model_charges, ("lab_stdout.log", "refine_lab_stdout.log"))
mesh_rows = []
for label in ("tabletop_proxy", "tabletop_proxy_far", "tower_needle_unit", "tower_proxy"):
    xyz, b0 = base[label]
    xyz1, b1 = fine[label]
    assert math.dist(xyz, xyz1) < 1e-10
    change = abs(b1/b0-1)
    mesh_rows.append(dict(case=label, x_m=xyz[0], y_m=xyz[1], z_m=xyz[2],
                          b_base_C_per_V=b0, b_fine_C_per_V=b1, relative_change=change,
                          below_five_percent=change<.05))
save("lab_mesh_check.csv", list(mesh_rows[0]), mesh_rows)


def load_record(r):
    with np.load(DATA / "cache" / (r["tag"] + ".npz")) as z:
        assert z["local"].shape[1] == 12
        arr = z["local"][:, 5, :].astype(float)
        n = len(arr)//2
        power = arr[:2*n].reshape(n, 2, -1).mean(axis=1)*1e12
        f = z["local_hz"]
    t = (np.arange(n)+.5)/5
    if r["switch0_s"] and r["switch1_s"]:
        a, b = float(r["switch0_s"]), float(r["switch1_s"])
        windows = ((max(.6, a-2.8), a-.65), (a+.65, b-.65), (b+.65, min(t[-1]+.05, b+3.2)))
    else:
        windows = NOMINAL
    masks = [(t-.1>=lo-1e-9)&(t+.1<=hi+1e-9) for lo,hi in windows]
    if min(m.sum() for m in masks)<3:
        masks = [(t-.1>=lo-1e-9)&(t+.1<=hi+1e-9) for lo,hi in NOMINAL]
    return f, power, masks


def estimate(f, power, masks, halfwidth):
    band = np.flatnonzero((f>=42200)&(f<=42260))
    side = ((f>=42080)&(f<=42170))|((f>=42290)&(f<=42380))
    peak = band[np.argmax(power[:,band],axis=1)]
    idx = peak[:,None]+np.arange(-halfwidth,halfwidth+1)
    n = 2*halfwidth+1
    total = np.take_along_axis(power,idx,axis=1).sum(axis=1)
    net = total-n*np.median(power[:,side],axis=1)
    net_mid, net_pre, net_post = (float(np.median(net[masks[i]])) for i in [1,0,2])
    on = net_mid-(net_pre+net_post)/2
    return on, abs(net_pre-net_post), float(np.median(f[peak[masks[1]]]))


records = []
for r in read(DATA/"42k_by_file_channel.csv"):
    group = GROUPS.get((r["device"],r["condition"]))
    if not group or r["clean"] != "False" or r["channel"] != "6":
        continue
    f, p, w = load_record(r)
    if min(m.sum() for m in w)<3:
        continue
    for h in (1,2):
        delta, drift, peak = estimate(f,p,w,h)
        records.append(dict(group=group, file=r["tag"], reference=r["reference"],
            peak_Hz=peak, bins=2*h+1, delta_uV2=delta, off_drift_uV2=drift,
            excess_uV=math.sqrt(max(0,delta))))
assert len({r["group"] for r in records}) == len(set(GROUPS.values()))
save("peak_window_file_results.csv", list(records[0]), records)


def group(g, bins):
    return [r for r in records if r["group"]==g and r["bins"]==bins]


rng = np.random.default_rng(20261130)
pairs = []
for g in ("tc1_right","tc2_right","tc2_left"):
    for bins in (3,5):
        a,b = [np.array([r["excess_uV"] for r in group(g+"_"+v,bins)]) for v in ("8","16")]
        ar,br = [np.median(rng.choice(x,(20000,len(x)),replace=True),axis=1) for x in (a,b)]
        lo,hi = np.quantile(br/ar,[.025,.975])
        pairs.append(dict(configuration=g,bins=bins,n_8=len(a),n_16=len(b),z_8_uV=np.median(a),
            z_16_uV=np.median(b),ratio_16_over_8=np.median(b)/np.median(a),
            descriptive_bootstrap_low=lo,descriptive_bootstrap_high=hi))
save("voltage_pair_results.csv", list(pairs[0]), pairs)

# One-sided empirical envelope, not a formal population detection limit.
near = float(next(r["z_8_uV"] for r in pairs if r["configuration"]=="tc2_right" and r["bins"]==3))
far = group("tc2_far_8",3)
bg = group("tc2_far_blank_nonmatched",3)
matched_power = max(0,*(r["delta_uV2"] for r in far),*(r["off_drift_uV2"] for r in far))
matched_envelope = math.sqrt(matched_power)
envelope = math.sqrt(max(matched_power,*(abs(r["delta_uV2"]) for r in bg)))
ratio, ratio_fine = (m["tabletop_proxy"][1]/m["tabletop_proxy_far"][1] for m in (base,fine))
result = [dict(group="TC2 right 8 V",near_z_uV=near,n_far=len(far),n_aux_blank=len(bg),
               far_excess_median_uV=np.median([r["excess_uV"] for r in far]),
               matched_only_envelope_uV=matched_envelope,empirical_envelope_uV=envelope,
               b_ratio_base=ratio,b_ratio_fine=ratio_fine,
               predicted_far_base_uV=near/ratio,predicted_far_fine_uV=near/ratio_fine)]
save("distance_compatibility.csv",list(result[0]),result)
for row in (*mesh_rows,*pairs,*result):
    print(row)
