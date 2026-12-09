import pytest

from chaoslab.experiment import load_all, parse

BASE = {"name": "x", "title": "X", "hypothesis": "h", "rate": 5, "duration": 30}


def test_every_shipped_experiment_is_valid():
    experiments = load_all()
    assert len(experiments) >= 10
    assert len({e.name for e in experiments}) == len(experiments)
    for e in experiments:
        assert e.hypothesis, e.name
        assert all(0 <= s.at <= e.duration + 60 for s in e.steps), e.name


def test_defaults_are_filled_in():
    e = parse(BASE)
    assert e.expect["min_accept_rate"] == 0.99
    assert e.settle_timeout == 150
    assert e.steps == []


def test_steps_are_sorted_and_checked():
    e = parse({**BASE, "steps": [
        {"at": 20, "do": "start", "target": "kafka"},
        {"at": 5, "do": "stop", "target": "kafka"},
    ]})
    assert [s.at for s in e.steps] == [5, 20]
    assert e.steps[0].describe() == "stop target=kafka"


@pytest.mark.parametrize("steps", [
    [{"at": 1, "do": "explode", "target": "kafka"}],
    [{"at": 1, "do": "stop"}],
    [{"at": -1, "do": "heal"}],
    [{"do": "heal"}],
])
def test_bad_steps_are_rejected(steps):
    with pytest.raises(ValueError):
        parse({**BASE, "steps": steps})


def test_fault_window_must_be_complete_and_inside_the_load():
    with pytest.raises(ValueError):
        parse({**BASE, "fault_start": 5})
    with pytest.raises(ValueError):
        parse({**BASE, "fault_start": 20, "fault_end": 40})
    with pytest.raises(ValueError):
        parse({**BASE, "fault_start": 10, "fault_end": 10})


def test_unknown_expectation_is_rejected():
    with pytest.raises(ValueError):
        parse({**BASE, "expect": {"min_speed": 1}})
