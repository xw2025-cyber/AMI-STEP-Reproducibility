# AMI-STEP fitted models (R11.22)

EN27 and EN8 are separately fitted MIMIC-IV discrete-time multinomial elastic-net models. These are the exact fitted numeric parameters of the frozen Figure 6 calculator, not newly estimated models. The JSON files preserve the original numerical arrays and their feature order. They do not include patient records or individual predictions.

| File | Contents |
| --- | --- |
| EN27.json | 27 predictors; model-specific preprocessing, 3 × 60 coefficients, 3 intercepts |
| EN8.json | 8 predictors; model-specific preprocessing, 3 × 22 coefficients, 3 intercepts |
| features.csv | Input names, units, definitions and positions in both models |
| MODEL_PROVENANCE.json | Original parameter-file SHA-256 and JSON SHA-256 |
| predict.py | Standalone Python 3 inference |
| synthetic_reference.json | Existing constructed example and 14 frozen benchmark probabilities |

## Prediction

Use measurements available by T0, two hours before actual ICU transfer in this retrospective study. Supply the units and measurement windows in the manuscript and features.csv. Missing values should be omitted or supplied as JSON null, not zero. Sex is coded female = 1, male = 0, otherwise missing. The model coefficients are ordered as standardized features, missingness indicators in the same feature order, and indicators for days 2–7 (day 1 is the reference). Preprocessing uses each model's frozen median, clipping bounds, mean and scale. The softmax class order is 0 (continued hospitalization), 1 (in-hospital death) and 3 (live discharge). The daily conditional probabilities feed the competing-risk cumulative incidence recurrence.

Check the original constructed example without accessing any patient data or installing packages:

```bash
python3 models/R11_22/predict.py --check-reference
```

To calculate a prediction from a JSON object containing the required measurements:

```bash
python3 models/R11_22/predict.py --model EN27 --input /path/to/measurements.json
```

Substitute EN8 for the reduced model. The seven outputs are cumulative in-hospital death probabilities on a 0–1 scale at days 1–7 after transfer. The model is a research tool for the defined cohort, not a clinical transfer clearance or treatment rule. The public analysis sources are separate from inference; the entire database-to-publication pipeline has not been rerun.

## Development provenance

Development records document eICU-CRD evaluations before finalization of the predictor specifications; the final EN8 specification was locked before the reported eICU-CRD evaluation. The authors confirm that eICU-CRD outcomes and predictive performance did not inform predictor or algorithm selection or hyperparameter tuning. The final coefficients and preprocessing were fitted in MIMIC-IV.
