"""Generate the FaIR summaries needed for the description paper figures."""

import os
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from fair import FAIR
from fair.interface import initialise
from fair.io import read_properties

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
from scripts.paper_fair_inputs import (
    MARKERS,
    configure_paper_species,
    prepare_fair_emissions,
    prepare_fair_forcing,
)

TEMPERATURE_BASELINE = (1850, 1900)


def temperature_anomaly(temperature):
    """Express each member's temperature relative to its own 1850-1900 mean."""
    baseline = temperature.sel(timebounds=slice(*TEMPERATURE_BASELINE))
    return temperature - baseline.mean(dim="timebounds")


def export_summary(model, output_dir: Path) -> None:
    """Write the summaries consumed by the selected paper figures."""
    temperatures = []
    forcing = []
    concentrations = []
    emissions = []
    for scenario in model.scenarios:
        # Re-baseline each ensemble member before taking percentiles, so the
        # plumes are percentiles of anomalies rather than of absolute warming.
        temperature = temperature_anomaly(model.temperature.sel(scenario=scenario, layer=0))
        temperatures.append(pd.DataFrame({
            "Scenario": scenario,
            "Baseline": f"{TEMPERATURE_BASELINE[0]}-{TEMPERATURE_BASELINE[1]}",
            "Year": model.timebounds,
            "Temperature_median": temperature.median(dim="config").values,
            "Temperature_p05": temperature.quantile(0.05, dim="config").values,
            "Temperature_p95": temperature.quantile(0.95, dim="config").values,
        }))
        ozone = model.forcing.sel(scenario=scenario, specie="Ozone")
        forcing.append(pd.DataFrame({
            "Scenario": scenario,
            "Species": "Ozone",
            "Year": model.timebounds,
            "Forcing_median": ozone.median(dim="config").values,
            "Forcing_p05": ozone.quantile(0.05, dim="config").values,
            "Forcing_p95": ozone.quantile(0.95, dim="config").values,
        }))
        for species in ("CH4", "N2O", "Equivalent effective stratospheric chlorine"):
            concentration = model.concentration.sel(scenario=scenario, specie=species)
            concentrations.append(pd.DataFrame({
                "Scenario": scenario,
                "Species": species,
                "Year": model.timebounds,
                "Concentration_median": concentration.median(dim="config").values,
                "Concentration_p05": concentration.quantile(0.05, dim="config").values,
                "Concentration_p95": concentration.quantile(0.95, dim="config").values,
            }))
        for species in ("CO2 FFI", "CO2 AFOLU", "CH4", "Sulfur", "VOC", "CO", "NOx", "NH3"):
            emissions.append(pd.DataFrame({
                "Scenario": scenario,
                "Species": species,
                "Year": model.timepoints,
                "Emissions": model.emissions.sel(
                    scenario=scenario, specie=species, config=model.configs[0]
                ).values,
            }))
    for rows, filename in (
        (temperatures, "fair_temperature_1750-2500.csv"),
        (forcing, "fair_forcing_1750-2500.csv"),
        (concentrations, "fair_concentration_ghgs_1750-2500.csv"),
        (emissions, "fair_emissions_by_species.csv"),
    ):
        pd.concat(rows, ignore_index=True).to_csv(output_dir / filename, index=False)


def main() -> None:
    data_dir = Path(os.environ.get("FLEX_DATA_DIR") or REPO_ROOT / "data").expanduser()
    calibration = data_dir / "fair-inputs" / "fair-1.6.0-calibration-inputs"
    parameters_file = calibration / "calibrated_constrained_parameters.csv"
    species_file = calibration / "species_configs_properties.csv"
    volcanic_file = calibration / "volcanic_forcing_timebounds_cmip7.csv"
    emissions_file = REPO_ROOT / "outputs" / "continuous_emissions_timeseries_1750_2500.csv"
    for path in (parameters_file, species_file, volcanic_file, emissions_file):
        if not path.is_file():
            raise FileNotFoundError(f"Required FaIR input not found: {path}")

    configurations = pd.read_csv(parameters_file, index_col=0)
    if configurations.empty:
        raise ValueError(f"No calibrated configurations in {parameters_file}")
    if len(configurations) > 100:
        indices = np.linspace(0, len(configurations) - 1, 100, dtype=int)
        configurations = configurations.iloc[indices]

    model = FAIR()
    model.define_time(1750, 2501, 1)
    model.define_scenarios(list(MARKERS))
    species, properties = read_properties(str(species_file))
    properties = configure_paper_species(properties)
    model.define_species(species, properties)
    model.define_configs(configurations.index)
    model.ch4_method = "Thornhill2021"
    model.allocate()

    model.fill_from_pandas("emissions", prepare_fair_emissions(pd.read_csv(emissions_file)))
    model.fill_from_pandas(
        "forcing",
        prepare_fair_forcing(pd.read_csv(volcanic_file), model.timebounds),
    )
    model.fill_species_configs(str(species_file))
    model.override_defaults(str(parameters_file))
    model.climate_configs["stochastic_run"][:] = False
    initialise(model.concentration, model.species_configs["baseline_concentration"])
    initialise(model.forcing, 0)
    initialise(model.temperature, 0)
    initialise(model.cumulative_emissions, 0)
    initialise(model.airborne_emissions, 0)
    initialise(model.ocean_heat_content_change, 0)
    model.run()

    output_dir = REPO_ROOT / "outputs" / "paper_fair"
    output_dir.mkdir(parents=True, exist_ok=True)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered")
        export_summary(model, output_dir)
    print(f"Saved FaIR summaries to {output_dir}")


if __name__ == "__main__":
    main()
