import sys
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
import pytest

matplotlib.use("Agg")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import paper_figures
from scripts.paper_fair_inputs import MARKERS


def test_selected_figures_with_synthetic_data(monkeypatch, tmp_path):
    years = np.array([1850, 1900, 2020, 2050, 2100, 2150, 2200, 2300, 2500])
    temperature = pd.DataFrame([
        {
            "Scenario": scenario, "Year": year,
            "Temperature_median": year / 1000, "Temperature_p05": year / 1000 - 0.1,
            "Temperature_p95": year / 1000 + 0.1,
        }
        for scenario in MARKERS for year in years
    ])
    emissions = pd.DataFrame([
        {"Scenario": scenario, "Species": species, "Year": year, "Emissions": 1.0}
        for scenario in MARKERS
        for species in ("CO2 FFI", "CO2 AFOLU", "CH4", "Sulfur", "VOC", "CO", "NOx", "NH3")
        for year in years
    ])
    concentration = pd.DataFrame([
        {
            "Scenario": scenario, "Species": species, "Year": year,
            "Concentration_median": 1.0, "Concentration_p05": 0.8, "Concentration_p95": 1.2,
        }
        for scenario in MARKERS
        for species in ("CH4", "N2O", "Equivalent effective stratospheric chlorine")
        for year in years
    ])
    forcing = pd.DataFrame([
        {
            "Scenario": scenario, "Species": "Ozone", "Year": year,
            "Forcing_median": 1.0, "Forcing_p05": 0.8, "Forcing_p95": 1.2,
        }
        for scenario in MARKERS for year in years
    ])
    continuous = pd.DataFrame([
        {
            "model": model, "scenario": scenario, "region": "World",
            "variable": variable,
            "unit": "Mt CO2/yr" if "CO2" in variable else "kt CFC11/yr" if "CFC11" in variable else "Mt X/yr",
            **{str(year): 2.0 if variable == "Emissions|CO2|Gross Positive Emissions" else 1.0
               for year in years},
        }
        for scenario, model in MARKERS.values()
        for variable in ("Emissions|CO2|Gross Positive Emissions", "Emissions|CH4",
                         "Emissions|Sulfur", "Emissions|CFC11", "Emissions|BC",
                         "Emissions|CO", "Emissions|N2O")
    ])
    regional = pd.DataFrame([{
        "scenario": MARKERS["M"][0], "variable": "Emissions|OC|Energy",
        "region": "Region A", "unit": "Mt OC/yr", **{str(year): 1.0 for year in years},
    }])
    saved = {}
    gross_panels = []

    def capture(fig, path):
        saved[path.name] = len(fig.axes)
        if path.name == "S01_Gross_emissions.png":
            gross_panels.extend(
                (ax.get_title(), ax.get_ylabel(), ax.get_xlim(), ax.lines[0].get_ydata().copy())
                for ax in fig.axes
            )
        paper_figures.plt.close(fig)

    monkeypatch.setattr(paper_figures, "save", capture)
    paper_figures.plot_narratives(temperature, emissions, tmp_path)
    paper_figures.plot_storylines(emissions, tmp_path)
    paper_figures.plot_methane_sulfur(emissions, tmp_path)
    paper_figures.plot_ozone(emissions, concentration, forcing, tmp_path)
    paper_figures.plot_emissions_exploration(continuous, tmp_path)
    paper_figures.plot_oc_regional(regional, tmp_path)

    assert saved == {
        "F06_vl_narrative.png": 2,
        "F05_l_ln_narrative.png": 2,
        "F04_ml_m_narrative.png": 2,
        "F03_h_hl_narrative.png": 2,
        "F01_storyline_types_CO2.png": 4,
        "F02_ch4_1750_2500.png": 2,
        "S04_Ozone_stability_exploration.png": 8,
        "S02_Emissions_factor_exploration.png": 6,
        "Emissions_exploration_absolute.png": 6,
        "S01_Gross_emissions.png": 6,
        "S03_sector_region_trajectories_OC_M.png": 3,
    }
    for _, _, xlim, values in gross_panels[:5]:
        assert xlim == (2000, 2200)
        np.testing.assert_array_equal(values, [1.0] * 4)
    title, ylabel, xlim, values = gross_panels[5]
    assert title == "(f) Gross CO₂ emissions"
    assert ylabel == "Gross CO₂ emissions (Mt CO2/yr)"
    assert xlim == (2000, 2200)
    np.testing.assert_array_equal(values, [2.0] * 4)


def test_continuous_series_rejects_duplicate_world_rows():
    scenario, model = MARKERS["M"]
    row = {
        "scenario": scenario, "model": model, "region": "World",
        "variable": "Emissions|CH4", "2100": 1.0,
    }
    with pytest.raises(ValueError, match="Expected one World row"):
        paper_figures.continuous_series(pd.DataFrame([row, row]), "M", "Emissions|CH4")


def test_temperature_anomaly_rebaselines_each_member():
    xr = pytest.importorskip("xarray")
    from scripts.paper_fair_simulation import temperature_anomaly

    years = np.arange(1840, 1911)
    # Two members with different 1850-1900 means: offsets 0 and 2 K.
    data = np.stack([np.zeros(len(years)), np.full(len(years), 2.0)], axis=1)
    temperature = xr.DataArray(data, coords={"timebounds": years, "config": ["a", "b"]},
                               dims=("timebounds", "config"))
    anomaly = temperature_anomaly(temperature)
    np.testing.assert_allclose(anomaly.values, 0.0)


def test_oc_regional_legend_lists_every_region_with_distinct_colours(monkeypatch, tmp_path):
    scenario, model = MARKERS["M"]
    regions = [f"{model}|Region {i:02d}" for i in range(26)]
    rows = [
        {"model": model, "scenario": scenario, "variable": variable, "region": region,
         "unit": "Mt OC/yr", "2050": 1.0, "2100": 1.0, "2300": 1.0}
        # The first panel only has one region: the legend must still list all 26.
        for variable, panel_regions in (("Emissions|OC|Aircraft", regions[:1]),
                                        ("Emissions|OC|Energy Sector", regions))
        for region in panel_regions
    ]
    # Another model's rows for the same scenario name must be ignored.
    rows.append({**rows[0], "model": "Other model", "region": "Other model|World"})
    legends = []

    def capture(fig, path):
        legends.extend(fig.legends)
        paper_figures.plt.close(fig)

    monkeypatch.setattr(paper_figures, "save", capture)
    paper_figures.plot_oc_regional(pd.DataFrame(rows), tmp_path)

    (legend,) = legends
    labels = [text.get_text() for text in legend.get_texts()]
    assert labels == [f"Region {i:02d}" for i in range(26)]
    colours = {tuple(line.get_color()) for line in legend.get_lines()}
    assert len(colours) == 26
