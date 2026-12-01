"""Reproduce the selected description paper figures from FLEX and FaIR outputs."""

import sys
import warnings
from math import ceil
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
from scripts.paper_fair_inputs import MARKERS


COLORS = {
    "VL": "#16188F", "LN": "#0097a0", "L": "#20A359",
    "ML": "#907000", "M": "#fc7b03", "H": "#a41212", "HL": "#8a10a8",
}
TARGETS = {
    "CH4": dict(zip(MARKERS, (95, 150, 95, 120, 450, 520, 110))),
    "Sulfur": dict(zip(MARKERS, (20, 10, None, 20, 20, 50, 10))),
}


def year_columns(df):
    years = []
    for column in df.columns:
        try:
            year = float(column)
        except (TypeError, ValueError):
            continue
        years.append((year, column))
    if not years:
        raise ValueError("No year columns in emissions data")
    return sorted(years)


def series(df, scenario, species):
    result = df[(df["Scenario"] == scenario) & (df["Species"] == species)]
    if result.empty:
        raise ValueError(f"No {species} data for {scenario}")
    return result.sort_values("Year")


def continuous_series(df, scenario, variable):
    name, model = MARKERS[scenario]
    rows = df[
        (df["scenario"] == name) & (df["model"] == model)
        & (df["region"] == "World") & (df["variable"] == variable)
    ]
    if len(rows) != 1:
        raise ValueError(f"Expected one World row for {scenario}, {variable}; found {len(rows)}")
    years = year_columns(rows)
    unit = rows.iloc[0]["unit"] if "unit" in rows.columns else ""
    values = rows.iloc[0][[c for _, c in years]].to_numpy(dtype=float)
    return np.array([y for y, _ in years]), values, unit


def short_unit(unit):
    """'Mt CH4/yr' -> 'Mt CH4': the axis label already says 'per year' where needed."""
    return str(unit).removesuffix("/yr").strip()


def aligned_emissions(emissions, scenario):
    fossil = series(emissions, scenario, "CO2 FFI")
    afolu = series(emissions, scenario, "CO2 AFOLU")
    if not np.array_equal(fossil["Year"].to_numpy(), afolu["Year"].to_numpy()):
        raise ValueError(f"CO2 emissions years do not match for {scenario}")
    return fossil["Year"].to_numpy(), fossil["Emissions"].to_numpy() + afolu["Emissions"].to_numpy()


def save(fig, path):
    fig.savefig(path)
    plt.close(fig)
    print(f"Saved {path}")


def plot_narratives(temperature, emissions, output):
    specs = [
        (["VL"], "SSP1-VL: Very Low Emissions pathway", 2.5, "F06_vl_narrative.png"),
        (["L", "LN"], "SSP2-L and SSP2-LN: mitigation and overshoot", 3, "F05_l_ln_narrative.png"),
        (["ML", "M"], "SSP2-ML and SSP2-M: current-policy range", 7, "F04_ml_m_narrative.png"),
        (["H", "HL"], "SSP3-H and SSP5-HL: high emissions and high CDR", 10, "F03_h_hl_narrative.png"),
    ]
    for scenarios, title, ymax, filename in specs:
        fig, axes = plt.subplots(1, 2, figsize=(10, 4))
        for i, scenario in enumerate(scenarios):
            years, net = aligned_emissions(emissions, scenario)
            style = "-" if i == 0 else "--"
            color = COLORS[scenario]
            axes[0].plot(years, net, color=color, lw=2, ls=style, label=scenario)
            temp = temperature[temperature["Scenario"] == scenario]
            if temp.empty:
                raise ValueError(f"No temperature data for {scenario}")
            axes[1].fill_between(
                temp["Year"], temp["Temperature_p05"], temp["Temperature_p95"],
                color=color, alpha=0.25 if len(scenarios) == 1 else 0.2, lw=0,
            )
            axes[1].plot(temp["Year"], temp["Temperature_median"],
                         color=color, lw=2, ls=style, label=scenario)
        axes[0].axhline(0, color="k", lw=0.5, ls=":")
        axes[0].set_ylabel("Net CO₂ (FFI + AFOLU), GtCO₂ yr⁻¹")
        axes[0].set_title("(a) Net CO₂ emissions")
        for value in (1.5, 2.0):
            axes[1].axhline(value, color="#888", lw=0.8, ls="--")
        axes[1].set_ylim(0, ymax)
        axes[1].set_ylabel("Temperature anomaly, K")
        axes[1].set_title("(b) Temperature (rel. 1850–1900)")
        for ax in axes:
            ax.set_xlim(2020, 2500)
            ax.grid(alpha=0.3)
            ax.set_xlabel("Year")
            if len(scenarios) > 1:
                ax.legend()
            ax.text(2053, ax.get_ylim()[1] * 0.95, "← IAM | FLEX →",
                    fontsize=8, color="#999", ha="left")
            ax.axvline(2100, color="#aaa", lw=1, ls=":", zorder=0)
        fig.suptitle(title, fontsize=12, fontweight="bold")
        fig.tight_layout()
        save(fig, output / filename)


def plot_storylines(emissions, output):
    fig, axes = plt.subplots(2, 2, figsize=(15, 9))
    t = np.linspace(0, 400, 1000)
    sigmoid = lambda center, width: 1 / (1 + np.exp(-(t - center) / width))
    cs = 1 - sigmoid(200, 20)
    scs = (np.exp(-t / 50) * 0.6 + 0.4) * (1 - sigmoid(280, 20))
    ax = axes[0, 0]
    for values, color, label in ((cs, "#2c7bb6", "CS"), (scs, "#d7191c", "SCS")):
        ax.plot(t + 2100, values * 10, lw=2, color=color, label=label)
    ax.axhline(0, color="k", lw=0.5, ls=":")
    ax.set_xlim(2100, 2500)
    ax.set_ylim(-1, 12)
    ax.set_xlabel("Year")
    ax.set_ylabel("CO₂ Total  (schematic units)")
    ax.set_title("(a) Storyline types: CS, SCS")
    ax.legend()
    ax.grid(alpha=0.3)

    for scenario in MARKERS:
        afolu = series(emissions, scenario, "CO2 AFOLU")
        fossil = series(emissions, scenario, "CO2 FFI")
        years, net = aligned_emissions(emissions, scenario)
        mask = years >= 1900
        axes[0, 1].plot(years[mask], afolu["Emissions"].to_numpy()[mask], color=COLORS[scenario], lw=1.8, label=scenario)
        axes[1, 0].plot(years[mask], fossil["Emissions"].to_numpy()[mask], color=COLORS[scenario], lw=1.8, label=scenario)
        axes[1, 1].plot(years[mask], np.cumsum(net)[mask] / 1e3, color=COLORS[scenario], lw=1.8, label=scenario)
    for ax, xmax, text_x in ((axes[0, 1], 2200, 2077), (axes[1, 0], 2500, 2052), (axes[1, 1], 2500, 2052)):
        ax.axvline(2100, color="#aaa", lw=1, ls=":", zorder=0)
        ax.axhline(0, color="k", lw=0.5, ls=":")
        ax.set_xlim(1900, xmax)
        ax.set_xlabel("Year")
        ax.legend(fontsize=8, ncol=2)
        ax.grid(alpha=0.3)
        ax.text(text_x, ax.get_ylim()[1] * 0.95, " ← IAM | FLEX →", fontsize=8, color="#999", ha="left")
    axes[0, 1].set_ylabel("CO₂ AFOLU GtCO₂ yr⁻¹")
    axes[0, 1].set_title("(b) Per-scenario AFOLU CO₂, 1900–2200")
    axes[1, 0].set_ylabel("CO₂ FFI GtCO₂ yr⁻¹")
    axes[1, 0].set_title("(c) Per-scenario fossil CO₂, 1900–2500")
    axes[1, 1].set_ylabel("Cumulative CO₂ TtCO₂")
    axes[1, 1].set_title("(d) Per-scenario cumulative total CO₂, 1900–2500")
    save(fig, output / "F01_storyline_types_CO2.png")


def plot_methane_sulfur(emissions, output):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for scenario in MARKERS:
        for ax, species in zip(axes, ("CH4", "Sulfur")):
            data = series(emissions, scenario, species)
            data = data[data["Year"] >= 1900]
            ax.plot(data["Year"], data["Emissions"], color=COLORS[scenario], lw=2, label=scenario)
            target = TARGETS[species][scenario]
            if target is not None:
                ax.plot(2300, target, "o", color=COLORS[scenario], ms=6, zorder=5)
    for ax in axes:
        ax.axvline(2100, color="#aaa", lw=1, ls=":", zorder=0)
        ax.set_xlim(1900, 2310)
        ax.set_ylim(bottom=0)
        ax.set_xlabel("Year")
        ax.legend(fontsize=9, ncol=2)
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("CH₄ emissions, Mt CH₄ yr⁻¹")
    axes[0].set_title("(a) Methane emissions 1900–2300: IAM + FLEX extension\n(circles = 2300 targets)")
    axes[1].set_ylabel("Sulfur emissions, Mt SO₂ yr⁻¹")
    axes[1].set_title("(b) Sulfur emissions 1900–2300: IAM + FLEX extension\n(circles = 2300 targets)")
    fig.tight_layout()
    save(fig, output / "F02_ch4_1750_2500.png")


def plot_ozone(emissions, concentration, forcing, output):
    fig, axes = plt.subplots(4, 2, figsize=(15, 15))
    specs = [
        ("Ozone", "(a) Ozone ERF", "W m⁻²", forcing, "Forcing_median"),
        ("NOx", "(b) NOx emissions", "Mt NOx yr⁻¹", emissions, "Emissions"),
        ("CH4", "(c) CH4 concentration", "ppb", concentration, "Concentration_median"),
        ("VOC", "(d) VOC emissions", "Mt VOC yr⁻¹", emissions, "Emissions"),
        ("CO", "(e) CO emissions", "Mt CO yr⁻¹", emissions, "Emissions"),
        ("Equivalent effective stratospheric chlorine", "(f) EESC concentration", "ppt", concentration, "Concentration_median"),
        ("NH3", "(g) NH3 emissions", "Mt NH3 yr⁻¹", emissions, "Emissions"),
        ("N2O", "(h) N2O concentrations", "ppb", concentration, "Concentration_median"),
    ]
    for ax, (species, title, unit, frame, column) in zip(axes.ravel(), specs):
        for scenario in MARKERS:
            data = series(frame, scenario, species)
            data = data[data["Year"].between(1850, 2500)]
            ax.plot(data["Year"], data[column], color=COLORS[scenario], lw=2, label=scenario)
            if column.endswith("median"):
                ax.fill_between(data["Year"], data[column.replace("median", "p05")],
                                data[column.replace("median", "p95")], color=COLORS[scenario], alpha=0.25, lw=0)
        ax.axvline(2100, color="#aaa", lw=1, ls=":", zorder=0)
        ax.set_xlabel("Year")
        label = "EESC" if species.startswith("Equivalent effective") else species
        ax.set_ylabel(f"{label} ({unit})")
        ax.set_title(title, fontsize=12)
        ax.grid(alpha=0.3)
        ax.set_xlim(1850, 2500)
        ax.legend(ncol=2, fontsize=9)
    fig.tight_layout()
    save(fig, output / "S04_Ozone_stability_exploration.png")


def plot_emissions_exploration(continuous, output):
    """S01 (absolute, with gross CO2 in panel f), S02 (ratio to gross CO2) and an
    unnumbered absolute-emissions figure. Units are read from the data."""
    gross_variable = "Emissions|CO2|Gross Positive Emissions"
    fig, axes = plt.subplots(3, 2, figsize=(15, 15))
    fig1, axes1 = plt.subplots(3, 2, figsize=(15, 15))
    fig2, axes2 = plt.subplots(3, 2, figsize=(15, 15))
    specs = [("CH4", "(a) Methane"), ("Sulfur", "(b) Sulfur"), ("CFC11", "(c) CFC11"),
             ("BC", "(d) BC"), ("CO", "(e) CO"), ("N2O", "(f) N2O")]
    for ax, ax1, ax2, (species, title) in zip(axes.ravel(), axes1.ravel(), axes2.ravel(), specs):
        unit = gross_unit = ""
        for scenario in MARKERS:
            years, gross, gross_unit = continuous_series(continuous, scenario, gross_variable)
            species_years, values, unit = continuous_series(continuous, scenario, f"Emissions|{species}")
            if not np.array_equal(years, species_years):
                raise ValueError(f"Emissions years do not match for {scenario}, {species}")
            mask = (years >= 2000) & (years < 2200)
            divisor = gross[mask]
            if np.any(divisor == 0):
                warnings.warn(f"Zero gross CO2 for {scenario}; emissions factors are undefined", stacklevel=2)
            ratio = np.divide(values[mask], divisor, out=np.full(divisor.shape, np.nan), where=divisor != 0)
            ax.plot(years[mask], ratio, color=COLORS[scenario], lw=2, label=scenario)
            ax1.plot(years[mask], values[mask], color=COLORS[scenario], lw=2, label=scenario)
            ax2.plot(years[mask], divisor if species == "N2O" else values[mask],
                     color=COLORS[scenario], lw=2, label=scenario)
        for current in (ax, ax1, ax2):
            current.axvline(2100, color="#aaa", lw=1, ls=":", zorder=0)
            current.set_title(title, fontsize=12)
            current.set_xlabel("Year")
            current.grid(alpha=0.3)
            current.set_xlim(2000, 2200)
            current.legend(ncol=2, fontsize=9)
        ax1.set_xlim(2050, 2150)
        ax.set_ylabel(f"{species} / gross CO₂ ({short_unit(unit)} per {short_unit(gross_unit)})")
        ax1.set_ylabel(f"{species} ({unit})")
        ax2.set_ylabel(f"{species} ({unit})")
        if species == "N2O":
            ax2.set_ylabel(f"Gross CO₂ emissions ({gross_unit})")
            ax2.set_title("(f) Gross CO₂ emissions", fontsize=12)
    for figure in (fig, fig1, fig2):
        figure.tight_layout()
    save(fig, output / "S02_Emissions_factor_exploration.png")
    save(fig1, output / "Emissions_exploration_absolute.png")
    save(fig2, output / "S01_Gross_emissions.png")


def plot_oc_regional(regional, output):
    years = year_columns(regional)
    year_values = np.array([int(y) for y, _ in years])
    columns = [column for _, column in years]
    variables = sorted(v for v in regional["variable"].dropna().unique() if isinstance(v, str) and v.startswith("Emissions|OC|"))
    if not variables:
        raise ValueError("No OC sub-sector variables in regional emissions")
    scenario_name, model = MARKERS["M"]
    selection = regional["scenario"] == scenario_name
    if "model" in regional.columns:
        selection &= regional["model"] == model
    scenario = regional[selection]
    if scenario.empty:
        raise ValueError("No regional emissions for M")
    regions = sorted(scenario[scenario["variable"].isin(variables)]["region"].dropna().unique())
    # tab20 + tab20b gives 40 distinct colours; IMAGE has 26 regions.
    palette = list(plt.get_cmap("tab20").colors) + list(plt.get_cmap("tab20b").colors)
    if len(regions) > len(palette):
        warnings.warn(f"{len(regions)} regions but only {len(palette)} distinct colours", stacklevel=2)
    colors = {region: palette[i % len(palette)] for i, region in enumerate(regions)}
    fig, axes = plt.subplots(ceil(len(variables) / 3), 3, figsize=(15.6, 3.6 * ceil(len(variables) / 3)), sharex=True)
    axes = np.atleast_1d(axes).ravel()
    for ax, variable in zip(axes, variables):
        rows = scenario[scenario["variable"] == variable]
        if rows.empty:
            ax.set_visible(False)
            continue
        for _, row in rows.sort_values("region").iterrows():
            mask = (year_values >= 2050) & (year_values <= 2300)
            ax.plot(year_values[mask], row[columns].to_numpy(dtype=float)[mask], lw=1.4,
                    alpha=0.95, color=colors[row["region"]], label=row["region"])
        units = rows["unit"].dropna().unique()
        ax.axhline(0, color="#777777", lw=0.7, ls=":")
        ax.grid(alpha=0.25)
        ax.set_title(variable.removeprefix("Emissions|OC|"), fontsize=13)
        ax.set_xlim(2050, 2300)
        ax.set_ylabel(units[0] if len(units) else "", fontsize=12)
    for ax in axes[len(variables):]:
        ax.set_visible(False)
    for ax in axes[-3:]:
        if ax.get_visible():
            ax.set_xlabel("Year", fontsize=12)
    # Legend from every region (not just those in the first panel), without the model prefix.
    handles = [plt.Line2D([], [], color=colors[region], lw=2) for region in regions]
    labels = [region.removeprefix(f"{model}|") for region in regions]
    ncols = min(5, len(labels))
    bottom = min(0.18, 0.025 + 0.025 * ceil(len(labels) / ncols))
    fig.legend(handles, labels, loc="lower center", ncol=ncols, frameon=False, bbox_to_anchor=(0.5, 0.01), fontsize=10)
    fig.suptitle(f"M ({model}): OC regional sub-sector emissions", y=1.02, fontsize=16)
    fig.tight_layout(rect=(0, bottom, 1, 0.98))
    save(fig, output / "S03_sector_region_trajectories_OC_M.png")


def main():
    outputs = REPO_ROOT / "outputs"
    fair = outputs / "paper_fair"
    temperature = pd.read_csv(fair / "fair_temperature_1750-2500.csv")
    if "Baseline" not in temperature.columns:
        raise ValueError(
            "fair_temperature_1750-2500.csv predates per-member re-baselining; "
            "re-run scripts/paper_fair_simulation.py"
        )
    emissions = pd.read_csv(fair / "fair_emissions_by_species.csv")
    concentration = pd.read_csv(fair / "fair_concentration_ghgs_1750-2500.csv")
    forcing = pd.read_csv(fair / "fair_forcing_1750-2500.csv")
    continuous = pd.read_csv(outputs / "continuous_emissions_timeseries_1750_2500.csv")
    regional = pd.read_csv(outputs / "extensions_full_emissions_timeseries_2023_2500.csv")
    destination = outputs / "paper_figures"
    destination.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.family": "sans-serif", "font.size": 11, "axes.titlesize": 11, "axes.labelsize": 11,
        "xtick.labelsize": 10, "ytick.labelsize": 10, "legend.fontsize": 9,
        "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150,
        "savefig.dpi": 300, "savefig.bbox": "tight",
    })
    plot_narratives(temperature, emissions, destination)
    plot_storylines(emissions, destination)
    plot_methane_sulfur(emissions, destination)
    plot_ozone(emissions, concentration, forcing, destination)
    plot_emissions_exploration(continuous, destination)
    plt.rcParams.update({
        "font.size": 12, "axes.titlesize": 12, "axes.labelsize": 12,
        "xtick.labelsize": 11, "ytick.labelsize": 11, "legend.fontsize": 10,
    })
    plot_oc_regional(regional, destination)


if __name__ == "__main__":
    main()
