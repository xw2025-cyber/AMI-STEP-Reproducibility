"""Compute AMI-STEP cumulative in-hospital mortality from frozen model arrays."""
import argparse
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent

def predict(model, values):
    if model not in ("EN27", "EN8"):
        raise ValueError("Unknown model.")
    p = json.loads((HERE / (model + ".json")).read_text())
    x, missing = [], []
    for i, key in enumerate(p["features"]):
        v = values.get(key)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)):
            raise ValueError("Expected a finite numeric measurement or null: " + key)
        missing.append(float(v is None))
        v = p["median"][i] if v is None else v
        x.append((min(max(v, p["lo"][i]), p["hi"][i]) - p["mean"][i]) / p["scale"][i])
    base = x + missing
    alive, death, discharge = 1.0, 0.0, 0.0
    all_days = []
    for day in range(1, 8):
        design = base + [float(day == j) for j in range(2, 8)]
        logits = [math.fsum(c * v for c, v in zip(row, design)) + b
                  for row, b in zip(p["coef"], p["intercept"])]
        top = max(logits)
        z = [math.exp(v - top) for v in logits]
        z = [v / math.fsum(z) for v in z]
        death += alive * z[1]
        discharge += alive * z[2]
        alive *= z[0]
        if abs(alive + death + discharge - 1.0) > 1e-10:
            raise ArithmeticError("Competing-event probability check failed.")
        all_days.append(death)
    return {"risk": all_days, "missing": int(sum(missing))}

def check_reference():
    ref = json.loads((HERE / "synthetic_reference.json").read_text())
    if ref.get("constructed_example_not_patient") is not True:
        raise ValueError("Reference must be the constructed example.")
    for model in ("EN27", "EN8"):
        actual = predict(model, ref["variables"])
        expected = ref["frozen_model_outputs"][model]
        error = max(abs(a - b) for a, b in zip(actual["risk"], expected["risk"]))
        if error > 1e-11 or actual["missing"] != expected["missing"]:
            raise ArithmeticError(model + " reference mismatch.")
        print(f"{model}: 7/7 reference probabilities matched; maximum absolute error {error:.3g}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["EN27", "EN8"])
    parser.add_argument("--input", type=Path, help="JSON object keyed by feature name; null for missing")
    parser.add_argument("--check-reference", action="store_true")
    args = parser.parse_args()
    if args.check_reference:
        check_reference()
    else:
        if not (args.model and args.input):
            parser.error("Use --check-reference, or specify --model and --input.")
        print(json.dumps(predict(args.model, json.loads(args.input.read_text())), indent=2))
