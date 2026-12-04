"""Clock/voltage characterization and shmoo of one chip, from the FT232H bench.

Same test content as the 2026-11-29 ESP32 characterization (chip 1):
  * frequency of all 20 clock configs at each VCORE (slow_clk_o x 1024,
    timed on the Saleae CH7 through the Logic 2 MCP endpoint);
  * at the shmoo configs: 3 golden + 10 random 256-point FFTs, 3 random
    1024-point FFTs (each checked word for word against fft_golden), and
    1024 random SRAM words written and read back.
Verdict as for chip 1: PASS = nothing wrong; MARGINAL = up to a third of
the FFT runs bad, with no SRAM error and no timeout; FAIL otherwise.

VCORE is set at the chip: the 0.5 ohm shunt drops 0.5 x I, so after the
reset is released the supply is raised by the measured current x 0.5 ohm
(never above 1.40 V).  VCORE only changes with the chip in reset.

    .venv/bin/python tools/chip_shmoo.py --out docs/chip2/shmoo
Results go to OUT/shmoo_points.csv, OUT/clock_table.csv and OUT/results.json,
written after every point.
"""
import argparse
import contextlib
import csv
import io
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "tools", ROOT / "tests"):
    sys.path.insert(0, str(p))
import edu36311a as supply  # noqa: E402
import logic2_mcp  # noqa: E402
import test_joe_fft as T  # noqa: E402
from ece598_scan import ScanError  # noqa: E402
from fft_golden import generate_vectors  # noqa: E402

SHUNT = 0.5
V_MAX = 1.40
VOLTS = [1.40, 1.35, 1.30, 1.25, 1.20, 1.15, 1.10, 1.05, 1.00, 0.95, 0.90, 0.875, 0.85,
         0.825, 0.80, 0.775, 0.75, 0.70]
SHMOO_CFGS = [0x08, 0x06, 0x05, 0x03, 0x04, 0x02]
LOW_V_EXTRA = [0x13, 0x10, 0x0C]          # also tested at <= 0.875 V, as for chip 1
ALL_CFGS = list(range(0x14))
GOLDEN_SEEDS = [9001, 9002, 9003]


def set_supply(v):
    if not 0.6 <= v <= V_MAX + 1e-9:
        raise ValueError(f"refusing {v} V")
    supply.q(f"VOLT {v:.4f},(@2)")
    time.sleep(0.15)


def current_a():
    return float(supply.q("MEAS:CURR? (@2)"))


def trim(v):
    """With the chip out of reset: raise the supply by I x R so the chip sits
    at v.  Returns (supply setting, current A, estimated chip voltage)."""
    v_set = v
    for _ in range(3):
        i = current_a()
        want = min(V_MAX, round(v + i * SHUNT, 4))
        if abs(want - v_set) < 0.0005:
            break
        v_set = want
        set_supply(v_set)
    i = current_a()
    return v_set, i, v_set - i * SHUNT


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def fft_runs(bus, n_golden, n256, n1024, rng):
    bad = timeouts = 0
    runs = []
    for s in GOLDEN_SEEDS[:n_golden]:
        runs.append(("golden", 256, s))
    runs += [("r256", 256, rng.getrandbits(32)) for _ in range(n256)]
    runs += [("r1024", 1024, rng.getrandbits(32)) for _ in range(n1024)]
    detail = {}
    for kind, pts, seed in runs:
        stages = pts.bit_length() - 1
        x, y = generate_vectors(pts, stages, seed)
        try:
            quiet(T.run_fft, bus, x, y, stages, 0.3)
            ok = True
        except ScanError as e:
            ok = False
            bad += 1
            timeouts += "timeout" in str(e)
        detail.setdefault(kind, [0, 0])
        detail[kind][0] += not ok
        detail[kind][1] += 1
    return bad, len(runs), timeouts, detail


def sram_check(bus, rng, words=1024):
    data = [rng.getrandbits(32) for _ in range(words)]
    errors = 0
    for w, d in enumerate(data):
        bus.sram_write(w, d)
    for w, d in enumerate(data):
        try:
            errors += bus.sram_read(w) != d
        except ScanError:
            errors += 1
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--volts", type=float, nargs="*", default=VOLTS)
    ap.add_argument("--n256", type=int, default=10)
    ap.add_argument("--n1024", type=int, default=3)
    ap.add_argument("--skip-freq", action="store_true", help="skip the all-config frequency table")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    st = supply.status()
    print("supply:", st, flush=True)
    if "VDDIO(CH3) out=1" not in st or "VCORE(CH2) out=1" not in st:
        raise SystemExit("power VDDIO (CH3) then VCORE (CH2) first")
    v_start = float(supply.q("VOLT? (@2)"))
    res_path = args.out / "results.json"
    results = json.loads(res_path.read_text()) if res_path.exists() else {"freq": [], "points": []}
    rng = random.Random(20261203)

    def save():
        res_path.write_text(json.dumps(results, indent=1))
        with open(args.out / "shmoo_points.csv", "w") as f:
            f.write("vcore_V,config,clock_MHz,verdict\n")
            for p in results["points"]:
                f.write(f"{p['v']:.3f},0x{p['cfg']:02X},{p['mhz'] or 0:.1f},{p['verdict']}\n")
        with open(args.out / "clock_table.csv", "w") as f:
            f.write("vcore_V,config,clock_MHz,supply_V,current_mA,chip_V_est\n")
            for p in results["freq"]:
                f.write(f"{p['v']:.3f},0x{p['cfg']:02X},{p['mhz'] or 0:.2f},{p['v_set']:.4f},"
                        f"{p['i_mA']:.2f},{p['v_chip']:.4f}\n")

    try:
        for v in args.volts:
            print(f"\n=== VCORE {v:.3f} V", flush=True)
            if not args.skip_freq:
                for cfg in ALL_CFGS:
                    for attempt in range(3):           # a config readback glitch is retried
                        set_supply(v)
                        try:
                            with T.connected(clock=cfg):
                                v_set, i, v_chip = trim(v)
                                time.sleep(0.02)
                                mhz = logic2_mcp.chip_clock_mhz(seconds=0.05 if cfg < 0x0C else 0.2)
                            break
                        except ScanError as e:
                            v_set, i, v_chip, mhz = v, 0.0, v, None
                            print(f"  freq 0x{cfg:02X}: scan error {e} (attempt {attempt + 1})", flush=True)
                    results["freq"].append({"v": v, "cfg": cfg, "mhz": mhz, "v_set": v_set,
                                            "i_mA": i * 1e3, "v_chip": v_chip})
                print("  freq: " + " ".join(f"{p['cfg']:02X}:{(p['mhz'] or 0):.0f}"
                                           for p in results["freq"] if p["v"] == v), flush=True)
                save()
            cfgs = SHMOO_CFGS + (LOW_V_EXTRA if v <= 0.875 + 1e-9 else [])
            for cfg in cfgs:
              for attempt in range(3):                 # retry only a config readback glitch
                set_supply(v)
                rec = {"v": v, "cfg": cfg, "attempt": attempt + 1}
                try:
                    with T.connected(clock=cfg) as bus:
                        v_set, i, v_chip = trim(v)
                        mhz = logic2_mcp.chip_clock_mhz(seconds=0.05 if cfg < 0x0C else 0.2)
                        bad, runs, tos, detail = fft_runs(bus, 3, args.n256, args.n1024, rng)
                        sram = sram_check(bus, rng)
                        i_end = current_a()
                    clean = sram == 0 and tos == 0
                    verdict = ("PASS" if bad == 0 and sram == 0
                               else "MARGINAL" if bad <= runs // 3 and clean else "FAIL")
                    rec.update(mhz=mhz, v_set=v_set, i_mA=i * 1e3, i_end_mA=i_end * 1e3, v_chip=v_chip,
                               bad=bad, runs=runs, timeouts=tos, sram_errors=sram, detail=detail,
                               verdict=verdict)
                except ScanError as e:
                    rec.update(mhz=None, verdict="FAIL", error=str(e))
                    if "clock configuration" in str(e) and attempt < 2:
                        print(f"  0x{cfg:02X}: {e}, retrying", flush=True)
                        continue
                results["points"] = [p for p in results["points"] if not (p["v"] == v and p["cfg"] == cfg)]
                results["points"].append(rec)
                save()
                print(f"  0x{cfg:02X} {rec.get('mhz') or 0:6.1f} MHz chip~{rec.get('v_chip', v):.3f} V "
                      f"{rec.get('i_mA', 0):5.1f} mA: {rec['verdict']} "
                      f"bad {rec.get('bad', '-')}/{rec.get('runs', '-')} to {rec.get('timeouts', '-')} "
                      f"sram {rec.get('sram_errors', '-')}{' ' + rec['error'] if 'error' in rec else ''}"
                      f"{f' (attempt {attempt + 1})' if attempt else ''}", flush=True)
                break
    finally:
        set_supply(v_start)
        print(f"\nVCORE back to {v_start:.4f} V; chip in reset", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
