from datetime import date, timedelta

import pytest

from scripts.civilian_empirical_co2 import evaluate


def fixture_csv(last=None, missing=False):
    lines = ["date,co2"]
    for start in (date(1978, 1, 7), date(1988, 1, 2), date(1998, 1, 3)):
        for i in range(54):
            day = start + timedelta(weeks=i)
            value = f"{300 + i / 10:.1f}"
            if start.year == 1998 and i == 53:
                if missing:
                    value = ""
                elif last is not None:
                    value = last
            lines.append(f"{day:%Y%m%d},{value}")
    return ("\n".join(lines) + "\n").encode("ascii")


def test_chronological_metrics_and_authority_boundary():
    report = evaluate(fixture_csv())
    assert report["selected_on_train_only"] == "trend"
    for window in report["windows"].values():
        assert window["count"] == 2
        assert window["methods"]["persistence"]["mae_ppm"] == 0.1
        assert window["methods"]["trend"]["mae_ppm"] == 0
        assert window["methods"]["seasonal52"]["mae_ppm"] == 5.2
    assert report["action_authorized"] is False
    assert report["publication_authorized"] is False


def test_future_change_cannot_change_training_selection_or_radius():
    prior = evaluate(fixture_csv())
    changed = evaluate(fixture_csv(last="400.0"))
    for key in ("selected_on_train_only", "train_radius_tenth_ppm"):
        assert changed[key] == prior[key]
    for key in ("train", "validation"):
        assert changed["windows"][key] == prior["windows"][key]
    assert changed["windows"]["test"] != prior["windows"]["test"]


def test_missing_target_excluded_for_every_method():
    report = evaluate(fixture_csv(missing=True))
    assert report["missing"] == 1
    assert report["windows"]["test"]["count"] == 1


@pytest.mark.parametrize(
    "raw",
    [
        b"timestamp,co2\n19780107,300.0\n",
        b"date,co2\n19780107,300.0\n19780107,301.0\n",
        b"date,co2\n19780108,300.0\n",
        b"date,co2\n19780107,NaN\n",
        b"date,co2\n19780107,300.01\n",
        b"date,co2\n19780107,300.0\n",
    ],
)
def test_invalid_or_insufficient_input_rejected(raw):
    with pytest.raises(ValueError):
        evaluate(raw)
