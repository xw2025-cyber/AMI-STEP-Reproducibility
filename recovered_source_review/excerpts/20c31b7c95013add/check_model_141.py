def check_model(model, result):
    risk = numeric_vector(result["risk"], model + " risk")
    require(risk == sorted(risk) and 0 <= risk[0] <= risk[-1] <= 1 and
            result["missing"] == 0, model + " invalid simulated risk result")
    err = max(abs(x-y) for x, y in zip(risk, RISKS[model]))
    require(err <= 1e-11, model + " D1-D7 mismatch with Figure 6 example")
    shap = result["shap"]
    base = numeric_vector(shap["base"], model + " reference")
    require(result["reference"] == "single_median_reference" and
            max(abs(x-y) for x, y in zip(base, BASE[model])) <= 1e-11,
            model + " median reference mismatch")
    rows = shap["values"]
    require(isinstance(rows, list) and len(rows) == len(FIELDS[model]), model + " SHAP dimensions")
    for row in rows:
        numeric_vector(row, model + " SHAP")
    residuals = [abs(base[i] + math.fsum(row[i] for row in rows) - risk[i]) for i in range(7)]
    require(max(residuals) <= 1e-10, model + " SHAP additivity failure")
    summary = {"risk_D1_D7": risk, "risk_D7_percent": "%.2f%%" % (risk[-1]*100),
               "reference": result["reference"], "max_risk_error": err,
               "max_shap_additivity_error": max(residuals), "features": len(rows)}
    if model == "EN27":
        values = {k: row[-1] for k, row in zip(FIELDS[model], rows)}
        top = sorted(values, key=lambda k: -abs(values[k]))[:5]
        require(top == list(TOP5) and all(abs(values[k]-TOP5[k]) <= 1e-10 for k in top),
                "Figure 6C SHAP contributions differ")
        summary["D7_top5_pp"] = {k: round(100*values[k], 3) for k in top}
    return summary
