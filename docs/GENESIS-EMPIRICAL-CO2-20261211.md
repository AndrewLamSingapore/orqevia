# GENESIS empirical qualification: historical atmospheric CO2

Status: executed offline on an external historical observation dataset; not production, host, aquatic, general reasoning, blind evaluation, or independent certification evidence.

## Evidence and reproducibility

- Source: statsmodels 0.14.6 bundled `datasets/co2/co2.csv`. Public-domain weekly Mauna Loa CO2 dataset, March 1958 through December 2001. Source attribution: Keeling, C.D. and T.P. Whorf (2004), Atmospheric CO2 concentrations derived from flask air samples at sites in the SIO network, CDIAC, Oak Ridge National Laboratory. See https://www.statsmodels.org/stable/datasets/generated/co2.html.
- Raw input SHA-256: `16695fa2786e53414e5a6b54767a3fdf5de99cfbc68617f69d1362d92776a92f`.
- Executed evaluator: `scripts/civilian_empirical_co2.py`; exact Git blob `4bec16990a90cfd85d5f5974befd30ab3d0971ad`; file SHA-256 `7069b6cf9b194e51e2a96f2b3899b29abc5b100be3744dcd70bc7b628c004a44`.
- Run with a local copy of the above CSV and verify its digest before comparison. No new runtime dependency, external API, or automatic dataset download. Python standard library only.
- Dates split by target: before 1980 (training), 1980–1989 (validation), 1990–2001 (test). The fixed split and algorithms were chosen by the evaluator author, not preregistered externally. Prior observations in a test window may inform the next weekly prediction; no target or future observation enters its own prediction. Require actual and exact 1-, 2-, and 52-week lag observations for every method. No imputation. 2,284 records, 59 missing, 2,104 common eligible targets. Algorithms: persistence, two-point linear extrapolation, unadjusted 52-week seasonal persistence.
- Selection on training absolute error only. Intervals use the training nearest-rank 90th percentile absolute residual as radius; diagnostic coverage, not guaranteed predictive uncertainty.
- Separately executed pandas shift-based recomputation reproduced all nine MAEs and all three eligible counts. Same dataset, different arithmetic implementation; not independent provenance or evaluation by an external party.

## Observed results

| Window | Targets | Persistence MAE ppm | Trend MAE ppm | Seasonal MAE ppm |
| --- | ---: | ---: | ---: | ---: |
| Training | 970 | 0.378763 | 0.503505 | 1.098969 |
| Validation | 508 | 0.392126 | 0.511220 | 1.605512 |
| Test | 626 | 0.416134 | 0.542332 | 1.507827 |

Test absolute errors in tenth-ppm: 2605, 3395, 9439 respectively. Training-selected persistence wins all three windows, reducing test MAE versus trend by 23.27%. Its training radius is 0.8 ppm; trend 1.1 ppm; seasonal 2.0 ppm. Test coverage counts: persistence 557/626 (88.98%), trend 556/626 (88.82%), seasonal 482/626 (77.00%). Retain unfavorable results and do not promote the more complex candidates. The result is specific to one series and one-step weekly forecast.

## Qualification disposition

This is an observed retrospective algorithm experiment executed in an isolated analysis environment, not execution on ABEX or DELL. It does not validate the full synthetic family-labelled policy or a live ORQEVIA deployment. No independent externally held-out set, authentic live evidence ingress, semantic model evaluation, Library publication, automatic rollback, or control authority established. No physical actions or production changes. Require a separate domain-owned measured dataset, independently controlled evaluation, baseline reconciliation, and authenticated runtime receipts before promotion.
