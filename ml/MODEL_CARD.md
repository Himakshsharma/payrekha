# Risk model card

## Purpose

Flag unusual payments that already satisfy every hard rule, so that the user is asked first.
The score can only make a decision stricter. It can never unblock a payment. If the model
cannot be loaded or fails, the decision becomes "ask the user".

## Data

Every row is **synthetic** and comes from `ml/generate.py` (5,000 invented users, 100 days, seed 7).
**These results do not predict performance on real payments.** The people who wrote the attack
patterns also wrote the model, so real attackers will behave differently.

Genuine users in the data also make bulk purchases, buy late at night, try new shops and place
quick follow-up orders. Payments labelled as fraud follow five patterns: one large purchase, a
burst of small ones, a night purchase at a new shop, using up the whole budget at once, and
repeating the same basket.

## Method

- Eleven features, all known at decision time. Training and serving call the same function,
  `core/risk/features.py`.
- Validation and test use later dates **and** different users than training.
- The `repeat_basket` pattern never appears in training or validation. Its recall shows how the
  model does on an attack it has not seen.
- Three candidates: a simple rule, logistic regression and XGBoost. XGBoost is used only if it
  beats logistic regression by at least 0.02 PR-AUC on validation data.
- Scores are calibrated with Platt scaling on validation data.
- The threshold minimises cost on validation data. One missed fraud counts as 25 unnecessary
  approvals. That ratio is an assumption, not a measurement.
- Explanations are the three largest SHAP values: exact TreeSHAP from XGBoost, or
  weight times distance from the mean for the linear model.

## Results on the test set

<!-- results:start -->
Chosen model: **xgboost**, threshold 0.0368.

| Model | PR-AUC | Precision | Recall | False positive rate | Calibration error | Recall on the held-out pattern |
|---|---|---|---|---|---|---|
| rule | 0.227 | 28.6% | 58.5% (190 of 325) | 2.83% | n/a | 0.7% |
| logistic | 0.690 | 23.0% | 83.1% (270 of 325) | 5.37% | 0.0039 | 16.7% |
| xgboost | 0.821 | 30.9% | 88.6% (288 of 325) | 3.84% | 0.0011 | 4.0% |

| Attack pattern in the test set | Caught |
|---|---|
| big_ticket | 21 of 36 |
| small_burst | 210 of 224 |
| night_new_shop | 31 of 35 |
| budget_drain | 26 of 30 |

| Split | Rows | Fraud rows |
|---|---|---|
| train | 115510 | 2093 |
| val | 15699 | 366 |
| test | 17129 | 325 |
| held_out | 2852 | 2852 |
<!-- results:end -->

Reproduce with `python -m ml.train`.

## Limits

- Synthetic data only. No claim about real fraud rates or losses.
- New users have no history, so most features say little for their first payments.
- A patient attacker who copies the user's normal amount, hours and shops will not be flagged.
- Fraud rows inside one burst are related, so the effective number of attacks is smaller than the
  number of rows.
- The label is per payment. The first payment of a burst looks genuine and is usually missed.
