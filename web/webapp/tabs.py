"""The settings, the rules and the results of the NRZ and the PAM4 tab."""

import copy
from dataclasses import replace

import numpy as np

from pcie_eq.auto_advice import MARKED_DFE, MARKED_PHASE, MORE_TAPS_ADVICE, describe_outdated, phase_advice
from pcie_eq.auto_tune import (
    auto_dfe_taps, auto_pam4_dfe_taps, auto_receiver, auto_sampling_phase, measure_config_channel,
)
from pcie_eq.channel_models import NRZ_RATES, PAM4_RATES
from pcie_eq.crosstalk import FAR_END, MAX_STRENGTH, NEAR_END, Crosstalk
from pcie_eq.cursors import measure_cursors, pam4_tx_taps
from pcie_eq.dfe_view import SHOWN_SYMBOLS, axis_end, describe_isi, first_shown_symbol, sample_spread
from pcie_eq.eq_search import auto_ctle
from pcie_eq.eye_density import DENSITY_COLORS, accumulate_eye_density, density_levels
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI
from pcie_eq.link_result import last_stage
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.nrz_patterns import MENU_PATTERNS, RANDOM_PATTERN, generate_nrz_pattern_bits
from pcie_eq.pam4_rx import PAM4_LEVELS
from pcie_eq.patterns import generate_random_nrz_bits, generate_random_pam4_symbols
from pcie_eq.pcie6_dfe import FIRST_TAP_LIMIT, PCIE6_TAPS, WEIGHTED_SUM_LIMIT, pcie6_tap_ratios
from pcie_eq.pipeline import PAM4_WARMUP_SYMBOLS, run_simulation
from pcie_eq.preset_compare import statistical_config
from pcie_eq.preset_view import preset_name
from pcie_eq.reference_ctle import ADC_LIMITS_DB, REFERENCE_CTLE_RATES, ReferenceCtle, adc_range
from pcie_eq.result_texts import settings_rows
from pcie_eq.settings_format import (
    CUSTOM_PRESET as CUSTOM, DEFAULT_ADC_DB, DEFAULT_CROSSTALK, EYE_MODES, NO_CROSSTALK as STORED_NO_CROSSTALK, PCIE_REFERENCE,
    RX_VIEWS, SIMPLIFIED as STORED_SIMPLIFIED, SYMBOL_COUNT, channel_settings, pam4_from_digits, pam4_to_digits,
)
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS, sampling_phase_count, select_phase_centered_trace_starts
from pcie_eq.statistical_eye import DEFAULT_TARGET
from pcie_eq.tx_eq import (
    NRZ_LOWEST_CM1, PCIE_GEN6_PRESET_TAP_TABLE, PCIE_PRESET_DB_TABLE, calc_gen6_levels, calc_levels, constrain_gen6_taps,
    constrain_nrz_taps, db_to_taps, resolve_nrz_preset,
)
from webapp.channel import SPB, Channel
from webapp.controls import buttons, choice, explain, group, note, slider
from webapp.drawing import picture
from webapp.help import RESULT_TIPS, TIPS, bilingual

__all__ = ["NrzTab", "Pam4Tab"]

# The same as in the desktop program. tests/test_web.py compares them.
PLOT_BITS, EYE_UI, MAX_EYE_TRACES = 64, 2, 200
CTLE_ALPHA = 0.08
DENSITY_ROWS = 400

SIMPLIFIED, REFERENCE = "Simplified", "PCIe Reference"
VIEWS = ("Channel", "CTLE", "DFE")
NO_CROSSTALK = "None"
CROSSTALK_KINDS = {NO_CROSSTALK: None, "Far-end (FEXT)": FAR_END, "Near-end (NEXT)": NEAR_END}
RAW_EYE, CENTERED_EYE = "Raw Eye", "Common t_center Eye"
TAP_COUNTS = {"3 Taps": 3, f"{PCIE6_TAPS} Taps (PCIe 6.0)": PCIE6_TAPS}
# Names of the values in a settings file. The others have a different form there.
_STORED = {
    "preset": "preset", "mode": "mode", "cm2": "c_minus2", "cm1": "c_minus1", "cp1": "c_plus1", "noise": "noise_rms",
    "jitter": "jitter_rms_ui", "dj": "jitter_dj_ui", "dcd": "jitter_dcd_ui", "strength": "crosstalk_strength",
    "boost": "ctle_boost", "adc": "ctle_adc_db",
}
_CTLE_TYPES = {SIMPLIFIED: STORED_SIMPLIFIED, REFERENCE: PCIE_REFERENCE}
# What only the program itself needs to know.
_INTERNAL = {"taps", "auto_taps", "auto_phase", "mode"}


def _clip(value, low, high):
    return float(np.clip(float(value), low, high))


class _Tab:
    """
    What both tabs have in common.

    Settings are changed by name. values holds those that are not a part of the channel, and nothing in it is changed
    in place, so that a refused change can be taken back.
    """

    rates = {}
    tap_limits = {}

    def __init__(self, rng, units):
        """units are the PageUnits, which both tabs share."""
        self._rng, self._units = rng, units
        self.values = {"view": "Channel"}
        self.channel = Channel(self.rates)
        self._new_waveform()
        self._reset_transmitter()
        self._reset_channel()
        self._reset_receiver()

    # ---------- Settings ----------

    def _actions(self):
        return {
            "new_waveform": self._new_waveform, "reset_transmitter": self._reset_transmitter,
            "reset_channel": self._reset_channel, "reset_receiver": self._reset_receiver,
            "auto_dfe": self._auto_dfe, "auto_ctle": self._auto_ctle,
        }

    def _reset_channel(self):
        self.values |= {
            "alpha": 0.08, "noise": 0.0, "jitter": 0.0, "dj": 0.0, "dcd": 0.0, "crosstalk": NO_CROSSTALK,
            "strength": DEFAULT_CROSSTALK,
        }
        self.channel.reset()

    def _reset_receiver(self):
        self.values |= {"boost": 0.0, "ctle": SIMPLIFIED, "adc": DEFAULT_ADC_DB, "taps": (0.0,) * 3}
        self._forget_auto()

    def _forget_auto(self):
        """No value counts as one that an Auto button has chosen."""
        self.values["auto_taps"] = None

    def change(self, name, value):
        """Change one setting, or raise ValueError and keep the present ones."""
        before = self.state()
        self.channel.message = ""
        try:
            self._set(name, value)
            self._follow(name)
        except (ValueError, OSError):
            self.restore(before)
            raise
        return self.channel.message

    def state(self):
        """Return everything that decides the results."""
        return dict(self.values), copy.copy(self.channel), dict(self._bits)

    def restore(self, state):
        values, channel, bits = state
        self.values, self.channel, self._bits = dict(values), copy.copy(channel), dict(bits)

    @property
    def _symbols(self):
        return self._bits["symbols"]

    def _set(self, name, value):
        actions, values = self._actions(), self.values
        if name in actions:
            actions[name]()
        elif self.channel.change(name, value):
            pass
        elif name in self.tap_limits:
            self._use_taps({**{tap: values[tap] for tap in self.tap_limits}, name: float(value)})
        elif name in self._choices:
            if value not in self._choices[name]:
                raise ValueError(f"Unknown {name}: {value}")
            self._choose(name, value)
        elif name.startswith("dfe") and name[3:] in ("1", "2", "3"):
            taps = list(values["taps"])
            taps[int(name[3:]) - 1] = _clip(value, -0.5, 0.5)
            values["taps"] = tuple(taps)
        elif name == "adc":
            values["adc"] = round(float(value))
        elif name in self._limits:
            values[name] = _clip(value, *self._limits[name])
        else:
            raise ValueError(f"Unknown setting: {name}")

    @property
    def _choices(self):
        return {"preset": self.presets, "crosstalk": CROSSTALK_KINDS, "ctle": (SIMPLIFIED, REFERENCE), "view": VIEWS}

    _limits = {
        "alpha": (0.001, 0.3), "noise": (0.0, 0.2), "jitter": (0.0, 0.1), "dj": (0.0, MAX_DJ_UI), "dcd": (0.0, MAX_DCD_UI),
        "strength": (0.0, MAX_STRENGTH), "boost": (0.0, 1.0),
    }

    def _choose(self, name, value):
        if name == "preset":
            self._use_preset(value)
        else:
            self.values[name] = value

    def _follow(self, name):
        """Adjust the settings that depend on the changed one."""
        values = self.values
        if self.channel.rate in REFERENCE_CTLE_RATES:
            values["adc"] = int(np.clip(values["adc"], *adc_range(self.channel.rate)))
        else:
            values["ctle"] = SIMPLIFIED
        # Show a stage in which the change can be seen.
        if name.startswith("dfe"):
            values["view"] = "DFE"
        elif name in ("boost", "ctle", "adc") and values["view"] == "Channel":
            values["view"] = "CTLE"

    # ---------- Automatic settings ----------

    def _use_auto_taps(self, taps):
        self.values["taps"] = self.values["auto_taps"] = tuple(float(tap) for tap in taps)

    def _auto_dfe(self):
        tune = auto_dfe_taps if isinstance(self, NrzTab) else auto_pam4_dfe_taps
        self._use_auto_taps(tune(self.config()))
        self.values["view"] = "DFE"

    def _auto_stage(self):
        """Return the stage after which the eye should become as large as possible."""
        return self.values["view"]

    def _auto_ctle(self):
        if self.values["ctle"] != REFERENCE:
            return
        stage = "DFE" if self._auto_stage() == "DFE" else "CTLE"
        tuned = auto_ctle(self.config(), stage, self.target)
        self.values["adc"] = tuned.reference_ctle.adc_db
        if self.values["view"] == "Channel":
            self.values["view"] = "CTLE"
        self._use_receiver(tuned, stage)

    def _use_receiver(self, tuned, stage):
        if stage == "DFE":
            self._use_auto_taps(tuned.dfe_taps)

    def advice(self):
        """Return {action: (label, reason)} for the Auto buttons that would now choose something else."""
        marks = {}
        for action, label, present, tuned, tune, advise in self._autos():
            is_tuned = present == tuned
            if not is_tuned and advise is None:
                continue  # Values that were chosen by hand.
            better = tune()
            if better != present:
                reason = describe_outdated(better, tuned) if is_tuned else advise(better)
                if reason:
                    marks[action] = label, reason
        return marks

    # ---------- Settings files ----------

    def stored(self):
        """Return the settings as they are in a settings file."""
        values = self.values
        return {field: values[name] for name, field in _STORED.items() if name in values} | {
            "channel": {"lowpass_alpha": values["alpha"], **channel_settings(self.channel)},
            "crosstalk": CROSSTALK_KINDS[values["crosstalk"]] or STORED_NO_CROSSTALK,
            "rx_view": RX_VIEWS[VIEWS.index(values["view"])], "ctle_type": _CTLE_TYPES[values["ctle"]],
            "dfe_taps": list(values["taps"]),
        }

    def use_stored(self, settings):
        """Use the checked settings of a file."""
        self.channel.use_stored(settings["channel"])
        kind = settings["crosstalk"]
        self.values |= {name: settings[field] for name, field in _STORED.items() if field in settings} | {
            "alpha": settings["channel"]["lowpass_alpha"],
            "crosstalk": next(name for name, known in CROSSTALK_KINDS.items() if (known or STORED_NO_CROSSTALK) == kind),
            "view": VIEWS[RX_VIEWS.index(settings["rx_view"])],
            "ctle": next(name for name, known in _CTLE_TYPES.items() if known == settings["ctle_type"]),
            "taps": tuple(settings["dfe_taps"]),
        }
        self._forget_auto()

    # ---------- Results of the windows ----------

    @property
    def stage(self):
        return self.values["view"]

    def use_result(self, result, with_ctle=False):
        """Use a PresetResult together with the receiver settings it was measured with."""
        if with_ctle:
            reference = result.config.reference_ctle
            if reference is None:
                self.values["boost"] = result.config.ctle_gain
            else:
                self.values["adc"] = reference.adc_db
            self.values["view"] = "DFE"
        self._use_preset(preset_name(result))
        self._use_measured(result)

    def use_rate(self, result, rate, line):
        """Use the line of a Channel at a data rate, with the noise, the jitter and the equalization found for it."""
        self.channel.use_line(line, rate)
        config = result.config
        self.values |= {
            "ctle": REFERENCE, "noise": config.noise_rms, "jitter": config.jitter_rms, "dj": config.jitter_dj,
            "dcd": config.jitter_dcd,
        }
        self.use_result(result, with_ctle=True)
        return self.channel.message

    def use_map(self, measured):
        """Use the MeasuredTaps of the tap map together with the receiver settings they were measured with."""
        if measured.preset is None:
            self._use_cell(measured.cm1, measured.cp1)
        else:
            self._use_preset(preset_name(measured))
        self._use_measured(measured)

    def _use_measured(self, measured):
        if measured.dfe_taps is not None:
            self._use_auto_taps(measured.dfe_taps)

    def is_in_use(self, result):
        """Tell whether the settings of a PresetResult are those of this tab."""
        config = self.config()
        return statistical_config(config, result.stage, self._phase_for(config, result)) == result.config

    def describe_settings(self, config):
        """Return the settings as (name, value) pairs. config is the present one."""
        kind, values = self.values["crosstalk"], self.values
        return settings_rows(
            config, self.units, preset=values["preset"], taps=[values[tap] for tap in self.tap_limits],
            channel=self.channel.full_description(values["alpha"]),
            crosstalk=kind if kind == NO_CROSSTALK else f"{kind}, strength {values['strength']:.3f}",
            pattern=self.pattern, phase=self.phase(config),
        )

    @property
    def units(self):
        """The EyeUnits at the selected data rate."""
        return self._units.at(self.channel.rate)

    # ---------- Controls ----------

    def describe(self):
        first, others = self.channel.controls()
        return {
            "name": self.name,
            "result_tips": {name: bilingual(tip) for name, tip in RESULT_TIPS[self.key].items()},
            "groups": explain(TIPS[self.key], [
                group("", self._buttons()),
                group("TX EQ", *self._transmitter()),
                group("Channel", *first, slider("alpha", "Low-pass Alpha", 0.001, 0.3, 0.001, 3), *others),
                group(
                    "Noise, Jitter, Crosstalk",
                    slider("noise", "Noise (RMS)", 0.0, 0.2, 0.001, 3),
                    slider("jitter", "Jitter (UI RMS)", 0.0, 0.1, 0.001, 3),
                    slider("dj", "DJ (UI p-p)", 0.0, MAX_DJ_UI, 0.001, 3),
                    slider("dcd", "DCD (UI p-p)", 0.0, MAX_DCD_UI, 0.001, 3),
                    choice("crosstalk", "Crosstalk", CROSSTALK_KINDS),
                    slider("strength", "Strength", 0.0, MAX_STRENGTH, 0.001, 3),
                ),
                group("RX EQ", *self._receiver()),
            ]),
        }

    def _receiver(self, before_view=(), before_taps=()):
        return [
            choice("view", "RX View", VIEWS), *before_view, choice("ctle", "CTLE Type", (SIMPLIFIED, REFERENCE)),
            slider("boost", "CTLE Boost", 0.0, 1.0, 0.001, 3),
            slider("adc", "CTLE Adc (dB)", *ADC_LIMITS_DB, 1, 0, auto="auto_ctle"),
            *before_taps, *(slider(f"dfe{number}", f"DFE Tap {number}", -0.5, 0.5, 0.001, 3) for number in (1, 2, 3)),
            buttons(("auto_dfe", "Auto DFE")),
        ]

    def _transmitter_taps(self):
        names = {"cm2": "C-2", "cm1": "C-1", "cp1": "C+1"}
        # The steps begin at a multiple of the step size.
        return [
            slider(tap, names[tap], np.floor(low * 1000) / 1000, high, 0.001, 4)
            for tap, (low, high) in self.tap_limits.items()
        ]

    def _settings(self):
        values = {name: value for name, value in self.values.items() if name not in _INTERNAL}
        taps = {f"dfe{number}": tap for number, tap in enumerate(self.values["taps"][:3], 1)}
        return values | taps | self.channel.settings()

    def _hidden(self):
        is_reference = self.values["ctle"] == REFERENCE
        return [
            *self.channel.hidden(), "boost" if is_reference else "adc",
            *(["strength"] if self.values["crosstalk"] == NO_CROSSTALK else []),
        ]

    def _notes(self):
        return self.channel.notes()

    # ---------- Results ----------

    def _common_config(self):
        """Return the settings that have the same name in both kinds of simulation."""
        values = self.values
        kind = CROSSTALK_KINDS[values["crosstalk"]]
        return {
            "symbols": self._symbols, "spb": SPB, "channel_alpha": values["alpha"],
            "channel": self.channel.channel_config(values["alpha"]), "ctle_gain": values["boost"], "ctle_alpha": CTLE_ALPHA,
            "reference_ctle": ReferenceCtle(self.channel.rate, values["adc"]) if values["ctle"] == REFERENCE else None,
            "dfe_taps": list(values["taps"]), "eye_ui": EYE_UI, "noise_rms": values["noise"],
            "jitter_rms": values["jitter"], "jitter_dj": values["dj"], "jitter_dcd": values["dcd"],
            "crosstalk": Crosstalk(kind, values["strength"]) if kind and values["strength"] > 0.0 else None,
        }

    def result(self, is_density=False):
        """
        Simulate. Return a dict of texts and numbers, and a dict of arrays for the plots.

        Voltages are in the unit that is shown. is_density colors the eye by how often the signal passes each point.
        """
        config = self.config()
        result = run_simulation(config)
        view, shown, scale = self.values["view"], PLOT_BITS * SPB, self.units.voltage_scale
        wave = result.ch_wave if view == "Channel" else result.ctle_wave
        arrays = {"tx": result.tx_wave[:shown], "channel": result.ch_wave[:shown]}
        if view != "Channel":
            arrays["ctle"] = result.ctle_wave[:shown]
        data = {
            "settings": self._settings(), "hidden": self._hidden(), "notes": self._notes(), "parts": self.channel.parts(),
            "ranges": {}, "unavailable": {}, "spb": SPB,
            "wave_title": self.wave_title, "wave_end": scale * self._wave_end(arrays), "x_label": self.x_label,
            "voltage_label": f"Voltage{self.units.voltage_unit}",
        }
        if self.channel.rate in REFERENCE_CTLE_RATES:
            data["ranges"]["adc"] = adc_range(self.channel.rate)
        else:
            data["unavailable"]["ctle"] = {REFERENCE: f"none for {self.channel.rate}"}
        data |= self._measure(result, config, view)
        if view == "DFE":
            data["dfe"] = self._add_dfe_view(result, arrays, *self._dfe_sampling(result, config))
        else:
            starts, end = self._trace_starts(wave, result, config, None if is_density else MAX_EYE_TRACES), self._axis_end(wave)
            data["eye_end"] = scale * end
            if is_density:
                data["eye_image"], levels = self._density_image(wave, starts, end, scale)
            else:
                arrays["eye"] = wave[starts[:, None] + np.arange(EYE_UI * SPB)].ravel()
        shown = {
            name: np.ascontiguousarray(values * (1.0 if name.endswith("_time") else scale), dtype=np.float32)
            for name, values in arrays.items()
        }
        return data, shown | ({"density": levels} if "eye_image" in data else {})

    @staticmethod
    def _density_image(wave, starts, end, scale):
        length = EYE_UI * SPB
        density = accumulate_eye_density(wave, starts, length, end, rows=DENSITY_ROWS)
        return picture("density", density_levels(density), DENSITY_COLORS, (0.0, (length - 1) / SPB, -scale * end, scale * end))

    def _add_dfe_view(self, result, arrays, phase, warmup, thresholds, levels):
        """Add the samples of the DFE view to the arrays, and return what else it shows."""
        before, after, decided = result.dfe_input_samples, result.dfe_corrected_samples, result.dfe_decisions
        sent = self._symbols
        first, units = first_shown_symbol(sent, warmup), self.units
        # A late sampling phase leaves no sample for the last symbol.
        index = np.arange(first, min(first + SHOWN_SYMBOLS, len(after)))
        every = np.arange(warmup, len(after))
        end = first + SHOWN_SYMBOLS + 1
        wave = result.ctle_wave[first * SPB:end * SPB]
        wrong = ~np.isclose(decided, sent[:len(decided)])
        if thresholds is None:
            wrong[:] = False
        arrays |= {
            "dfe_wave": wave, "dfe_time": index + phase / SPB, "before": before[index], "after": after[index],
            "all_before": before[every], "all_after": after[every],
        }
        spreads = [sample_spread(samples[every], sent[every]) for samples in (before, after)]
        return {
            "first": first, "end": end,
            "decided": np.argmin(np.abs(np.subtract.outer(decided[index], levels)), axis=1).tolist(),
            "wrong": wrong[index].tolist(), "all_wrong": np.flatnonzero(wrong[every]).tolist(),
            "thresholds": [units.voltage_scale * float(threshold) for threshold in (() if thresholds is None else thresholds)],
            "axis_end": units.voltage_scale * axis_end(
                max(np.max(np.abs(values), initial=0.0) for values in (wave, before[every], after[every]))
            ),
            "note": f"{describe_isi(*spreads)}: spread {units.voltage_cell(spreads[0])} → {units.voltage(spreads[1])}",
        }


class NrzTab(_Tab):
    """PCIe 1.0 to 5.0."""

    key, name, wave_title, x_label = "nrz", "Gen1~5 NRZ", "PCIe TX EQ Waveform", "Bit / UI"
    rates, target = NRZ_RATES, DEFAULT_TARGET["NRZ"]
    presets = (CUSTOM, *(f"Preset {number}" for number in PCIE_PRESET_DB_TABLE))
    tap_limits = {"cm1": (NRZ_LOWEST_CM1, 0.0), "cp1": (-0.3, 0.0)}

    def __init__(self, rng, units):
        super().__init__(rng, units)
        pre_db, de_db = 1.5, -3.5
        self.values["cm1"], self.values["cp1"] = db_to_taps(pre_db, de_db)
        self.values |= {"preset": CUSTOM, "decibels": (pre_db, de_db), "mode": "db"}

    # ---------- Settings ----------

    def _actions(self):
        return super()._actions() | {"reset": self._reset, "auto_phase": self._auto_phase}

    @property
    def _choices(self):
        return super()._choices | {"pattern": MENU_PATTERNS}

    def _new_waveform(self):
        self._bits = {"random": generate_random_nrz_bits(SYMBOL_COUNT, rng=self._rng)}
        self._use_pattern(RANDOM_PATTERN)

    def _use_pattern(self, name):
        self.values["pattern"] = name
        random = self._bits["random"]
        bits = random if name == RANDOM_PATTERN else generate_nrz_pattern_bits(name, SYMBOL_COUNT)
        self._bits["symbols"] = 2 * bits.astype(random.dtype) - 1

    def _reset(self):
        self._reset_transmitter()
        self._reset_channel()
        self._reset_receiver()
        self._use_pattern(RANDOM_PATTERN)
        self.values["view"] = "Channel"

    def _reset_transmitter(self):
        self._use_preset("Preset 4")

    def _reset_receiver(self):
        super()._reset_receiver()
        self.values["phase"] = 0.5

    def _choose(self, name, value):
        if name == "pattern":
            self._use_pattern(value)
        else:
            super()._choose(name, value)

    def _set(self, name, value):
        if name == "phase":
            self.values["phase"] = round(_clip(value, 0.0, (sampling_phase_count(SPB) - 1) / SPB) * SPB) / SPB
        else:
            super()._set(name, value)

    def _use_preset(self, name):
        self.values["preset"] = name
        if name != CUSTOM:
            self.values["cm1"], self.values["cp1"], *decibels = resolve_nrz_preset(int(name.split()[-1]))
            self.values |= {"decibels": tuple(decibels), "mode": "preset"}

    def _use_taps(self, taps):
        cm1, cp1 = constrain_nrz_taps(taps["cm1"], taps["cp1"])
        self.values |= {"cm1": cm1, "cp1": cp1, "preset": CUSTOM, "decibels": self._decibels(cm1, cp1), "mode": "tap"}

    @staticmethod
    def _decibels(cm1, cp1):
        *_, pre_db, de_db = calc_levels(cm1, cp1)
        return _clip(pre_db, 0.0, 6.0), _clip(de_db, -12.0, 0.0)

    def _use_auto_phase(self, phase):
        self.values["phase"] = phase / SPB
        self.values["auto_phase"] = (phase / SPB,)

    def _forget_auto(self):
        super()._forget_auto()
        self.values["auto_phase"] = None

    def _auto_stage(self):
        return last_stage(self.config())

    def _auto_phase(self):
        stage = self._auto_stage()
        self._use_receiver(auto_receiver(self.config(), stage), stage)

    def _use_receiver(self, tuned, stage):
        super()._use_receiver(tuned, stage)
        self._use_auto_phase(tuned.sampling_phase)

    def _use_measured(self, measured):
        super()._use_measured(measured)
        self._use_auto_phase(measured.phase)

    def _use_cell(self, cm1, cp1):
        self._use_taps({"cm1": cm1, "cp1": cp1})

    @staticmethod
    def _phase_for(config, result):
        return config.sampling_phase

    @staticmethod
    def phase(config):
        """Return the sampling phase in samples."""
        return config.sampling_phase

    @property
    def pattern(self):
        return self.values["pattern"]

    def _autos(self):
        """Return (action, label if marked, values in use, last values of Auto, function for new ones, advice)."""
        config, stage = self.config(), self._auto_stage()
        return [
            (
                "auto_phase", MARKED_PHASE, (self.values["phase"],), self.values["auto_phase"],
                lambda: (auto_sampling_phase(config, stage) / SPB,),
                lambda better: phase_advice(config, stage == "DFE", round(better[0] * SPB)),
            ),
            (
                "auto_dfe", MARKED_DFE, self.values["taps"], self.values["auto_taps"],
                lambda: tuple(auto_dfe_taps(config)), None,
            ),
        ]

    # ---------- Settings files ----------

    def stored(self):
        return super().stored() | {
            "pattern": self.values["pattern"], "random_bits": "".join(map(str, self._bits["random"].tolist())),
            "sampling_phase_ui": self.values["phase"],
        }

    def use_stored(self, settings):
        super().use_stored(settings)
        self.values |= {
            "decibels": self._decibels(self.values["cm1"], self.values["cp1"]),
            "phase": round(settings["sampling_phase_ui"] * SPB) / SPB,
        }
        dtype = self._bits["random"].dtype
        self._bits = {"random": np.array(list(map(int, settings["random_bits"])), dtype=dtype)}
        self._use_pattern(settings["pattern"])

    # ---------- Controls ----------

    def _buttons(self):
        return buttons(
            ("new_waveform", "New Waveform"), ("reset_transmitter", "Reset TX EQ"), ("reset_channel", "Reset Channel"),
            ("reset_receiver", "Reset RX EQ"), ("reset", "Reset All"),
        )

    def _transmitter(self):
        return [
            choice("preset", "PCIe Preset", self.presets), choice("pattern", "Test Pattern", MENU_PATTERNS),
            *self._transmitter_taps(),
        ]

    def _receiver(self):
        last = (sampling_phase_count(SPB) - 1) / SPB
        return super()._receiver(before_view=[slider("phase", "Phase (UI)", 0.0, last, 1 / SPB, 3, auto="auto_phase")])

    # ---------- Results ----------

    def config(self):
        pre_db, de_db = self.values["decibels"]
        return NrzSimulationConfig(
            pre_db=pre_db, de_db=de_db, sampling_phase=round(self.values["phase"] * SPB), **self._common_config()
        )

    @staticmethod
    def _axis_end(wave):
        return 1.1 * max(1.3, float(np.max(np.abs(wave))))

    def _wave_end(self, waves):
        return max(map(self._axis_end, waves.values()))

    def _trace_starts(self, wave, result, config, limit):
        return select_phase_centered_trace_starts(
            len(wave), SPB, config.sampling_phase, limit or SYMBOL_COUNT, NRZ_WARMUP_SYMBOLS
        )

    def _dfe_sampling(self, result, config):
        return config.sampling_phase, NRZ_WARMUP_SYMBOLS, [0.0], [-1.0, 1.0]

    def _measure(self, result, config, view):
        metrics = {
            "Channel": result.channel_eye_metrics, "CTLE": result.ctle_eye_metrics, "DFE": result.dfe_eye_metrics,
        }[view]
        height, (cm1, cp1) = metrics.get("eye_height", 0.0), (self.values["cm1"], self.values["cp1"])
        rows = [
            ("Eye Height", self.units.voltage(height), height <= 0.0),
            ("Center Spread", self.units.voltage(metrics.get("center_spread", 0.0)), False),
            ("Pre / De", "{:.2f} / {:.2f} dB".format(*self.values["decibels"]), False),
            ("C-1 / C0 / C+1", f"{cm1 + 0.0:.4f} / {calc_levels(cm1, cp1)[0]:.4f} / {cp1 + 0.0:.4f}", False),
        ]
        if view == "DFE":
            rows.append(("Wrong Bits", str(metrics.get("error_count", 0)), False))
        return {
            "results": rows, "eye_problem": "eye closed" if height <= 0.0 else "", "has_sampling_line": True,
            "eye_title": {
                "Channel": "Eye Diagram after Channel", "CTLE": "Eye Diagram after CTLE",
                "DFE": "DFE Correction of Each Sample",
            }[view],
        }


class Pam4Tab(_Tab):
    """PCIe 6.0."""

    key, name, wave_title, x_label = "pam4", "Gen6 PAM4", "PAM4 TX EQ Waveform", "Symbol / UI"
    rates, target = PAM4_RATES, DEFAULT_TARGET["PAM4"]
    presets = (CUSTOM, *PCIE_GEN6_PRESET_TAP_TABLE)
    tap_limits = {"cm2": (0.0, 0.25), "cm1": (-0.3, 0.0), "cp1": (-0.25, 0.0)}

    def __init__(self, rng, units):
        super().__init__(rng, units)
        self.values["eye_mode"] = RAW_EYE

    # ---------- Settings ----------

    @property
    def _choices(self):
        return super()._choices | {"eye_mode": (RAW_EYE, CENTERED_EYE), "tap_count": TAP_COUNTS}

    def _new_waveform(self):
        self._bits = {"symbols": generate_random_pam4_symbols(SYMBOL_COUNT, rng=self._rng)}

    def _reset_transmitter(self):
        self._use_preset("Q0")

    def _use_preset(self, name):
        self.values["preset"] = name
        if name != CUSTOM:
            self.values |= zip(self.tap_limits, PCIE_GEN6_PRESET_TAP_TABLE[name])

    def _use_taps(self, taps):
        self.values |= {"preset": CUSTOM, **dict(zip(self.tap_limits, constrain_gen6_taps(**taps)))}

    def _choose(self, name, value):
        if name == "tap_count":
            self._use_tap_count(TAP_COUNTS[value])
        else:
            super()._choose(name, value)

    def _use_tap_count(self, count):
        """Keep the first three taps, unless Auto DFE has set them. The others are always set automatically."""
        taps, is_auto = self.values["taps"], self.values["taps"] == self.values["auto_taps"]
        tuned = tuple(auto_pam4_dfe_taps(replace(self.config(), dfe_taps=[0.0] * count)))
        if is_auto:
            self._use_auto_taps(tuned)
        else:
            self.values["taps"] = taps[:3] + tuned[3:]
        self.values["view"] = "DFE"

    def _use_cell(self, cm1, cp1):
        self.values |= {"preset": CUSTOM, "cm1": cm1, "cp1": cp1}

    @staticmethod
    def _phase_for(config, result):
        # The phase follows from the other settings, but the phase in use can be the one of another view.
        return result.phase

    pattern = "Random PAM4"

    @staticmethod
    def phase(config):
        """Return the sampling phase in samples."""
        return run_simulation(config).t_center_phase

    def _autos(self):
        """Like in NrzTab. The taps without a slider are never chosen by hand, so they should always fit."""
        config, taps = self.config(), self.values["taps"]
        return [(
            "auto_dfe", MARKED_DFE, taps, self.values["auto_taps"], lambda: tuple(auto_pam4_dfe_taps(config)),
            lambda better: None if taps[3:] == better[3:] else MORE_TAPS_ADVICE,
        )]

    # ---------- Settings files ----------

    def stored(self):
        return super().stored() | {
            "eye_mode": EYE_MODES[self.values["eye_mode"] == CENTERED_EYE], "symbols": pam4_to_digits(self._symbols),
        }

    def use_stored(self, settings):
        super().use_stored(settings)
        self.values["eye_mode"] = (RAW_EYE, CENTERED_EYE)[EYE_MODES.index(settings["eye_mode"])]
        self._bits = {"symbols": pam4_from_digits(settings["symbols"])}

    def _settings(self):
        count = len(self.values["taps"])
        return super()._settings() | {"tap_count": next(name for name, size in TAP_COUNTS.items() if size == count)}

    # ---------- Controls ----------

    def _buttons(self):
        return buttons(
            ("new_waveform", "New Waveform"), ("reset_transmitter", "Reset TX EQ"), ("reset_channel", "Reset Channel"),
            ("reset_receiver", "Reset RX EQ"),
        )

    def _transmitter(self):
        return [choice("preset", "Gen6 Preset", self.presets), *self._transmitter_taps()]

    def _receiver(self):
        rows = super()._receiver(
            before_view=[choice("eye_mode", "Eye Mode", (RAW_EYE, CENTERED_EYE))],
            before_taps=[choice("tap_count", "DFE Taps", TAP_COUNTS)],
        )
        return [*rows, note("taps_note")]

    def _hidden(self):
        hidden = super()._hidden()
        if self.values["view"] == "DFE":
            hidden.append("eye_mode")  # The DFE works on one sample per symbol, so it has no eye diagram.
        return hidden if len(self.values["taps"]) == PCIE6_TAPS else [*hidden, "taps_note"]

    def _notes(self):
        return super()._notes() | {"taps_note": self._taps_note}

    # ---------- Results ----------

    def config(self):
        values = self.values
        return Pam4SimulationConfig(
            cm2=values["cm2"], cm1=values["cm1"], cp1=values["cp1"], old_phase=SPB // 2,
            phase_stage="DFE" if values["view"] == "DFE" else "CTLE", **self._common_config()
        )

    def result(self, is_density=False):
        self._taps_note = ""
        data, arrays = super().result(is_density)
        data["notes"]["taps_note"] = self._taps_note
        return data, arrays

    @staticmethod
    def _axis_end(wave):
        return max(1.4, 1.1 * float(np.max(np.abs(wave))))

    def _wave_end(self, waves):
        return max(self._axis_end(wave) for name, wave in waves.items() if name != "tx")

    def _trace_starts(self, wave, result, config, limit):
        length = EYE_UI * SPB
        starts = np.arange(20 * SPB, len(wave) - length, SPB)
        if self.values["eye_mode"] == CENTERED_EYE:
            starts = np.arange(20 * SPB + result.t_center_phase, len(wave), SPB) - length // 2
            starts = starts[(starts >= 0) & (starts + length <= len(wave))]
        if limit is not None and starts.size > limit:
            starts = starts[np.linspace(0, starts.size - 1, limit, dtype=int)]
        return starts

    def _dfe_sampling(self, result, config):
        return result.t_center_phase, PAM4_WARMUP_SYMBOLS, result.stages["DFE"].thresholds, PAM4_LEVELS

    def _measure(self, result, config, view):
        measured = result.stages[view]
        metrics, values = measured.eye_metrics, self.values
        heights = {name: metrics[f"{name}_eye"] for name in ("upper", "middle", "lower")}
        closed = [name for name, height in heights.items() if height <= 0.0]
        problem = "all eyes closed" if len(closed) == 3 else (
            f"{' and '.join(closed)} eye{'s' * (len(closed) > 1)} closed" if closed else ""
        )
        c0 = calc_gen6_levels(values["cm2"], values["cm1"], values["cp1"])[0]
        units = self.units
        opening_texts = " / ".join(
            units.voltage_cell(height) if units.is_physical else f"{height + 0.0:.3f}" for height in heights.values()
        ) + (" mV" if units.is_physical else "")
        tap_texts = " / ".join(f"{tap + 0.0:.3f}" for tap in (values["cm2"], values["cm1"], c0, values["cp1"]))
        self._taps_note = self._describe_taps(result, config, view)
        return {
            "results": [
                ("Min Eye", units.voltage(metrics["minimum_eye"]), metrics["minimum_eye"] <= 0.0),
                ("Upper / Middle / Lower", opening_texts, False),
                ("Center Spread", units.voltage(metrics["center_spread"]), False),
                ("Symbol / Bit Errors", f"{measured.symbol_errors} / {measured.bit_errors}", False),
                ("Sampling Phase", f"{result.t_center_phase / SPB:.3f} UI", False),
                ("C-2 / C-1 / C0 / C+1", tap_texts, False),
            ],
            "eye_problem": problem, "has_sampling_line": values["eye_mode"] == CENTERED_EYE,
            "eye_title": {
                "Channel": "PAM4 Eye Diagram after Channel", "CTLE": "PAM4 Eye Diagram after CTLE",
                "DFE": "PAM4 DFE Correction of Each Sample",
            }[view],
        }

    def _describe_taps(self, result, config, view):
        """Show the taps without a slider, and in the DFE view how close all taps are to the limits."""
        taps = self.values["taps"]
        if len(taps) != PCIE6_TAPS:
            return ""
        text = f"Taps 4 to 16: {', '.join(f'{round(tap, 3) + 0.0:.3f}' for tap in taps[3:])}"
        if view != "DFE":
            return text
        main = measure_cursors(
            measure_config_channel(config), pam4_tx_taps(config.cm2, config.cm1, config.cp1), result.t_center_phase, SPB,
            config.ctle_gain, reference_ctle=config.reference_ctle,
        )[0]
        first, weighted = pcie6_tap_ratios(taps, main)
        text += (
            f"\nPCIe 6.0 limits: tap 1 is {first:.2f} of the main cursor (at most {FIRST_TAP_LIMIT}), "
            f"the weighted sum is {weighted:.2f} (at most {WEIGHTED_SUM_LIMIT})."
        )
        # The text shows two decimals, so smaller differences are not named.
        is_over = first > FIRST_TAP_LIMIT + 0.005 or weighted > WEIGHTED_SUM_LIMIT + 0.005
        return text + (" Over the limit." if is_over else "")
