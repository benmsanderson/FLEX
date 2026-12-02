import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fair import FAIR

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.paper_fair_inputs import (
    MARKERS,
    configure_paper_species,
    fair_species,
    prepare_fair_emissions,
    prepare_fair_forcing,
)


def continuous_rows():
    return pd.DataFrame([
        {
            "model": model,
            "scenario": scenario,
            "region": "World",
            "workflow": "for_scms",
            "variable": "Emissions|CO2|Energy and Industrial Processes",
            "unit": "Mt CO2/yr",
            "1750": 1.0,
            "1751.0": 2.0,
        }
        for scenario, model in MARKERS.values()
    ])


@pytest.mark.parametrize(
    ("variable", "species"),
    [
        ("Emissions|CO2|Energy and Industrial Processes", "CO2 FFI"),
        ("Emissions|CO2|AFOLU", "CO2 AFOLU"),
        ("Emissions|HFC|HFC43-10", "HFC-4310mee"),
        ("Emissions|CFC11", "CFC-11"),
        ("Emissions|cC4F8", "c-C4F8"),
    ],
)
def test_fair_species(variable, species):
    assert fair_species(variable) == species


def test_prepare_fair_emissions_filters_regions_and_uses_midyear():
    data = continuous_rows()
    regional = data.iloc[[0]].copy()
    regional["region"] = "Europe"
    result = prepare_fair_emissions(pd.concat([data, regional]))

    assert result["scenario"].tolist() == list(MARKERS)
    assert result["variable"].unique().tolist() == ["CO2 FFI"]
    assert result.columns.tolist() == [
        "model", "long_scenario", "region", "variable", "unit", "scenario",
        "1750.5", "1751.5",
    ]
    assert result.loc[0, "1751.5"] == 2.0


def test_prepare_fair_emissions_rejects_missing_marker_and_duplicate_species():
    data = continuous_rows()
    with pytest.raises(ValueError, match="No World emissions for marker VL"):
        prepare_fair_emissions(data.iloc[1:])
    with pytest.raises(ValueError, match="Duplicate World species for VL"):
        prepare_fair_emissions(pd.concat([data, data.iloc[[0]]]))


def test_prepare_fair_forcing_uses_volcanic_values_and_zero_other_forcing():
    volcanic = pd.DataFrame({
        "Year": [1750, 1751],
        "volcanic_erf_rel_1850-2021": [0.1, -0.2],
    })
    forcing = prepare_fair_forcing(volcanic, np.array([1750, 1751]))

    assert len(forcing) == len(MARKERS) * 3
    for marker in MARKERS:
        rows = forcing[forcing["scenario"] == marker].set_index("variable")
        assert rows.loc["Volcanic", ["1750", "1751"]].tolist() == [0.1, -0.2]
        assert rows.loc["Solar", ["1750", "1751"]].tolist() == [0.0, 0.0]
        assert rows.loc["Irrigation", ["1750", "1751"]].tolist() == [0.0, 0.0]


def test_prepare_fair_forcing_rejects_missing_and_duplicate_years():
    volcanic = pd.DataFrame({
        "Year": [1750, 1751],
        "volcanic_erf_rel_1850-2021": [0.1, -0.2],
    })
    with pytest.raises(ValueError, match="finite value at every FaIR timebound"):
        prepare_fair_forcing(volcanic, np.array([1750, 1752]))
    with pytest.raises(ValueError, match="duplicate years"):
        prepare_fair_forcing(pd.concat([volcanic, volcanic.iloc[[0]]]), np.array([1750]))


def test_fair_accepts_forcing_with_land_use_calculated():
    types = {
        "CO2 AFOLU": ("co2 afolu", "emissions"),
        "Land use": ("land use", "forcing"),
        "Solar": ("solar", "forcing"),
        "Volcanic": ("volcanic", "forcing"),
        "Irrigation": ("unspecified", "forcing"),
    }
    properties = {
        name: {
            "type": kind, "input_mode": mode, "greenhouse_gas": False,
            "aerosol_chemistry_from_emissions": False,
            "aerosol_chemistry_from_concentration": False,
        }
        for name, (kind, mode) in types.items()
    }
    configured = configure_paper_species(properties)
    model = FAIR()
    model.define_time(1750, 1752, 1)
    model.define_scenarios(["VL"])
    model.define_configs(["test"])
    model.define_species(list(configured), configured)
    model.allocate()
    volcanic = pd.DataFrame({
        "Year": [1750, 1751, 1752],
        "volcanic_erf_rel_1850-2021": [0.1, -0.2, 0.3],
    })
    model.fill_from_pandas("forcing", prepare_fair_forcing(volcanic, model.timebounds))

    assert configured["Land use"]["input_mode"] == "calculated"
    np.testing.assert_allclose(
        model.forcing.sel(scenario="VL", config="test", specie="Volcanic"),
        [0.1, -0.2, 0.3],
    )
    for species in ("Solar", "Irrigation"):
        np.testing.assert_array_equal(
            model.forcing.sel(scenario="VL", config="test", specie=species),
            [0, 0, 0],
        )


def test_configure_paper_species_rejects_unexpected_prescribed_forcing():
    properties = {
        "Land use": {"type": "land use", "input_mode": "forcing"},
        "CO2 AFOLU": {"type": "co2 afolu", "input_mode": "emissions"},
        "Solar": {"type": "solar", "input_mode": "forcing"},
        "Volcanic": {"type": "volcanic", "input_mode": "forcing"},
        "Irrigation": {"type": "unspecified", "input_mode": "forcing"},
        "Contrails": {"type": "contrails", "input_mode": "forcing"},
    }
    with pytest.raises(ValueError, match="extra.*Contrails"):
        configure_paper_species(properties)
