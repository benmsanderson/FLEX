"""Prepare main's continuous emissions output for the paper's FaIR run."""

import re

import numpy as np
import pandas as pd


# Matches the marker definitions in notebooks/5191_extension.py.
MARKERS = {
    "VL": ("SSP1 - Very Low Emissions", "REMIND-MAgPIE 3.5-4.11"),
    "LN": ("SSP2 - Low Overshoot_a", "AIM 3.0"),
    "L": ("SSP2 - Low Emissions", "MESSAGEix-GLOBIOM-GAINS 2.1-M-R12"),
    "ML": ("SSP2 - Medium-Low Emissions", "COFFEE 1.6"),
    "M": ("SSP2 - Medium Emissions", "IMAGE 3.4"),
    "H": ("SSP3 - High Emissions", "GCAM 8s"),
    "HL": ("SSP5 - Medium-Low Emissions_a", "WITCH 6.0"),
}

SPECIAL_SPECIES = {
    "Emissions|CO2|Energy and Industrial Processes": "CO2 FFI",
    "Emissions|CO2|AFOLU": "CO2 AFOLU",
    "Emissions|HFC|HFC43-10": "HFC-4310mee",
}


def configure_paper_species(properties: dict) -> dict:
    """Use calculated land-use forcing and validate the prescribed drivers."""
    properties = {name: values.copy() for name, values in properties.items()}
    land_use = properties.get("Land use")
    afolu = properties.get("CO2 AFOLU")
    if land_use is None or land_use["type"] != "land use":
        raise ValueError("Calibration must define the Land use species")
    if afolu is None or afolu["type"] != "co2 afolu" or afolu["input_mode"] != "emissions":
        raise ValueError("Calculated land-use forcing requires CO2 AFOLU emissions")
    land_use["input_mode"] = "calculated"

    prescribed = {name for name, values in properties.items() if values["input_mode"] == "forcing"}
    expected = {"Volcanic", "Solar", "Irrigation"}
    if prescribed != expected:
        raise ValueError(
            "Unexpected prescribed forcing species: "
            f"missing {sorted(expected - prescribed)}, extra {sorted(prescribed - expected)}"
        )
    return properties


def fair_species(variable: str) -> str:
    """Translate the source notebook's IAMC names to FaIR species names."""
    if variable in SPECIAL_SPECIES:
        return SPECIAL_SPECIES[variable]
    name = variable.removeprefix("Emissions|").replace("HFC|", "")
    name = re.sub(r"^(CFC|HCFC|HFC|Halon)(\d)", r"\1-\2", name)
    return "c-C4F8" if name == "cC4F8" else name


def prepare_fair_emissions(continuous: pd.DataFrame) -> pd.DataFrame:
    """Return world marker emissions with FaIR species names and timepoints."""
    required = {"model", "scenario", "region", "variable", "unit"}
    missing = required.difference(continuous.columns)
    if missing:
        raise ValueError(f"Continuous emissions are missing columns: {sorted(missing)}")

    years = []
    for column in continuous.columns:
        try:
            year = float(column)
        except (TypeError, ValueError):
            continue
        years.append((year, column))
    years.sort()
    if not years or len({year for year, _ in years}) != len(years):
        raise ValueError("Continuous emissions must have unique numeric year columns")

    world = continuous.loc[continuous["region"] == "World"].copy()
    rows = []
    for marker, (scenario, model) in MARKERS.items():
        selected = world.loc[
            (world["scenario"] == scenario) & (world["model"] == model)
        ].copy()
        if selected.empty:
            raise ValueError(f"No World emissions for marker {marker}: {model}, {scenario}")
        selected["long_scenario"] = selected["scenario"]
        selected["scenario"] = marker
        selected["variable"] = selected["variable"].map(fair_species)
        if selected["variable"].duplicated().any():
            duplicates = selected.loc[selected["variable"].duplicated(False), "variable"].unique()
            raise ValueError(f"Duplicate World species for {marker}: {duplicates.tolist()}")
        rows.append(selected)

    emissions = pd.concat(rows, ignore_index=True)
    columns = ["model", "long_scenario", "region", "variable", "unit", "scenario"]
    columns.extend(column for _, column in years)
    emissions = emissions.loc[:, columns]
    return emissions.rename(columns={column: str(year + 0.5) for year, column in years})


def prepare_fair_forcing(volcanic: pd.DataFrame, years: np.ndarray) -> pd.DataFrame:
    """Build FaIR forcing rows using volcanic data and zero solar and irrigation."""
    required = {"Year", "volcanic_erf_rel_1850-2021"}
    missing = required.difference(volcanic.columns)
    if missing:
        raise ValueError(f"Volcanic forcing is missing columns: {sorted(missing)}")
    if volcanic["Year"].duplicated().any():
        raise ValueError("Volcanic forcing contains duplicate years")
    if len(years) == 0 or np.any(np.diff(years) <= 0):
        raise ValueError("FaIR timebounds must be nonempty and strictly increasing")

    values = volcanic.set_index("Year")["volcanic_erf_rel_1850-2021"].reindex(years)
    if values.isna().any() or not np.isfinite(values.to_numpy(dtype=float)).all():
        raise ValueError("Volcanic forcing must have a finite value at every FaIR timebound")

    rows = []
    for marker in MARKERS:
        for species in ("Volcanic", "Solar", "Irrigation"):
            forcing = values.to_numpy(dtype=float) if species == "Volcanic" else np.zeros(len(years))
            row = {"scenario": marker, "region": "World", "variable": species, "unit": "W m-2"}
            row.update({str(year): value for year, value in zip(years, forcing)})
            rows.append(row)
    return pd.DataFrame(rows)
