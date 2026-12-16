#!/usr/bin/env python3
"""
Find Argo floats from other national DACs that have entered Canadian waters.

The GDAC's global profile index (``ar_index_global_prof.txt.gz``) lists every
profile with its position, so one ~60 MB download is enough to pick out the
floats with at least one profile inside the Canadian EEZ. MEDS floats are
excluded: they are already served whole as DFO_MEDS_ARGO.

Of those floats, the ones listed in the synthetic (BGC) profile index
(``argo_synthetic-profile_index.txt.gz``) also have a ``<WMO>_Sprof.nc``, served
as ARGO_CANADA_EEZ_BGC.

The polygon is the Canadian EEZ + land shape CDE uses for OBIS discovery
(explore-cioos harvester/cde_harvester/data/canada_eez_land.wkt).
"""

import io
from importlib.resources import files

import pandas as pd
import requests
import shapely

INDEX_PATH = "ar_index_global_prof.txt.gz"
SPROF_INDEX_PATH = "argo_synthetic-profile_index.txt.gz"


def load_polygon():
    return shapely.from_wkt((files("cioos_ingest.argo") / "canada_eez_land.wkt").read_text())


def fetch_index(base_url, session=None, path=INDEX_PATH):
    session = session or requests
    resp = session.get(f"{base_url.rstrip('/')}/{path}", timeout=600)
    resp.raise_for_status()
    return read_index(io.BytesIO(resp.content))


def read_index(source):
    """Read the index's file/latitude/longitude columns (gzip inferred from bytes)."""
    return pd.read_csv(source, comment="#", usecols=["file", "latitude", "longitude"],
                       compression="gzip")


def floats_in_region(index, polygon, exclude_dacs=("meds",)):
    """Return sorted unique ``(dac, wmo)`` for floats with a profile inside ``polygon``."""
    df = index.dropna(subset=["latitude", "longitude"])
    # also drops the 99999 / 99.999 missing-position sentinels
    df = df[df.latitude.between(-90, 90) & df.longitude.between(-180, 180)]
    minx, miny, maxx, maxy = polygon.bounds
    df = df[df.longitude.between(minx, maxx) & df.latitude.between(miny, maxy)]
    df = df[shapely.contains_xy(polygon, df.longitude.to_numpy(), df.latitude.to_numpy())]
    parts = df.file.str.split("/", n=2, expand=True)
    pairs = set(zip(parts[0], parts[1])) if not df.empty else set()
    return sorted((dac, wmo) for dac, wmo in pairs if dac not in exclude_dacs)


def with_sprof(pairs, sprof_index):
    """Keep the ``(dac, wmo)`` pairs that appear in the synthetic profile index."""
    parts = sprof_index.file.str.split("/", n=2, expand=True)
    listed = set(zip(parts[0], parts[1])) if not sprof_index.empty else set()
    return [pair for pair in pairs if pair in listed]


def group_by_dac(pairs):
    """``[(dac, wmo), ...]`` -> ``{dac: [wmo, ...]}`` in input order."""
    grouped = {}
    for dac, wmo in pairs:
        grouped.setdefault(dac, []).append(wmo)
    return grouped
