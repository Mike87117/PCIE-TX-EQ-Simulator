"""Reading impulse responses from CSV files."""

import ast
import inspect

import numpy as np
import pytest

import pcie_eq.impulse_csv as impulse_csv
from pcie_eq.channel_config import ChannelConfig, apply_channel
from pcie_eq.impulse_csv import load_impulse_csv


@pytest.fixture
def load(tmp_path):
    def _load(text, encoding="utf-8"):
        path = tmp_path / "impulse.csv"
        path.write_bytes(text.encode(encoding))
        return load_impulse_csv(path)
    return _load


def _two_columns(times, weights):
    return "time_ui,weight\n" + "\n".join(f"{t:.9f},{w:.12g}" for t, w in zip(times, weights))


def test_one_column_is_used_as_given(load):
    source = load("0.1\n0.6\n0.2\n0.1\n")
    assert source.values == (0.1, 0.6, 0.2, 0.1)
    assert source.impulse_zero_index == 1


@pytest.mark.parametrize("text, encoding", [
    ("weight\n1\n0.5\n", "utf-8"),
    ("weight\r\n1\r\n0.5\r\n", "utf-8-sig"),
    ("脈衝響應\n1\n0.5\n", "cp950"),
    ('# comment\n\n"1"\n"0.5",\n', "utf-8"),
])
def test_headers_encodings_comments_and_quotes(load, text, encoding):
    assert load(text, encoding).values == (1.0, 0.5)


@pytest.mark.parametrize("separator", [",", ";", "\t", " , "])
def test_two_columns_on_the_simulator_grid_are_unchanged(load, separator):
    source = load("".join(f"{5 + k / 32:.5f}{separator}{w}\n" for k, w in enumerate((0.1, 0.6, 0.2, 0.1))))
    np.testing.assert_allclose(np.trim_zeros(source.values), (0.1, 0.6, 0.2, 0.1), atol=1e-9)
    assert source.values[source.impulse_zero_index] == pytest.approx(0.6)


@pytest.mark.parametrize("step", [1 / 128, 1 / 50, 1 / 32, 1 / 20, 1 / 8])
def test_other_time_steps_keep_gain_shape_and_alignment(load, step):
    times = np.arange(0, 6, step)
    weights = np.exp(-(((times - 2) / 0.4) ** 2))
    weights /= weights.sum()
    source = load(_two_columns(times, weights))
    values = np.array(source.values)
    grid = (np.arange(values.size) - source.impulse_zero_index) / 32
    assert values.sum() == pytest.approx(1.0, abs=1e-9)
    assert (values * grid).sum() == pytest.approx(0.0, abs=1 / 32)
    expected = np.exp(-((grid / 0.4) ** 2)) / 32 / (0.4 * np.sqrt(np.pi))
    np.testing.assert_allclose(values, expected, atol=0.15 * expected.max())


def test_propagation_delay_is_removed(load):
    wave = np.repeat([1.0, -1.0, 1.0, 1.0], 32)
    source = load("\n".join(["0"] * 100 + ["1"]))
    result = apply_channel(wave, ChannelConfig(mode="impulse_response", impulse_source=source))
    np.testing.assert_allclose(result.values, wave, atol=1e-12)


@pytest.mark.parametrize("text, message", [
    ("", "no numbers"),
    ("only a header\n", "no numbers"),
    ("header\nsecond header\n1\n", "Line 2 is not numeric"),
    ("1\nabc\n", "Line 2 is not numeric"),
    ("1,2,3\n", "Line 1 has 3 columns"),
    ("0,1\n2\n", "Line 2 has 1 column"),
    ("1\nnan\n", "Line 2 contains a value that is not finite"),
    ("0\n0\n", "All values are zero"),
    ("1e9\n2e9\n", "too large"),
    ("1e308\n1e308\n", "too large"),
    ("0,1e308\n0.03,1e308\n", "too large"),
    ("0,1\n", "at least two rows"),
    ("0,1\n0.03,1\n0.09,1\n", "even steps"),
    ("0.06,1\n0.03,1\n0,1\n", "even steps"),
    ("0,1\n0,1\n", "even steps"),
    ("0,1\n1,0.5\n", "time step is 1 UI"),
    ("0.001\n" * 8193, "limit is 256 UI"),
    ("".join(f"{k / 32},0.001\n" for k in range(9000)), "limit is 256 UI"),
])
def test_bad_files_are_explained(load, text, message):
    with pytest.raises(ValueError, match=message):
        load(text)


def test_oversized_file_is_rejected(load, monkeypatch):
    monkeypatch.setattr(impulse_csv, "MAX_FILE_BYTES", 3)
    with pytest.raises(ValueError, match="10 MB"):
        load("0.5\n0.5\n")


def test_reader_does_not_import_the_gui():
    tree = ast.parse(inspect.getsource(impulse_csv))
    modules = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert modules == {"pcie_eq.impulse_source"}
