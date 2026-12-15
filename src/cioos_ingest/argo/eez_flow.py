#!/usr/bin/env python3
"""
Prefect entrypoint for Argo floats from other DACs in Canadian waters.

Daily batch flow: read the GDAC global profile index, select every non-MEDS
float with at least one profile inside the Canadian EEZ (see argo.eez), mirror
each float's whole-history ``<WMO>_prof.nc`` from its ``dac/<dac>/`` tree, then
publish them as ARGO_CANADA_EEZ (served by datasets.d/ARGO_CANADA_EEZ.xml in
cioos-co-erddap). The index is historical, so the selected set only grows and
nothing is pruned.
"""

import os
from pathlib import Path

from prefect import flow, task
from prefect.cache_policies import NO_CACHE
from prefect.logging import get_run_logger

from cioos_ingest.argo import download as argo_download
from cioos_ingest.argo import eez
from cioos_ingest.publish import publish_files

DATA_DIR = Path(os.environ.get("ARGO_EEZ_DATA_DIR", "data"))
DATASET_NAME = os.environ.get("ARGO_EEZ_DATASET_NAME", "ARGO_CANADA_EEZ")
CRON = os.environ.get("ARGO_EEZ_CRON", "0 8 * * *")
GDAC_URL = os.environ.get("ARGO_GDAC_URL", argo_download.GDAC_URL)

NC_DIR = DATA_DIR / "nc"


def _floats_from_env():
    raw = os.environ.get("ARGO_EEZ_FLOATS", "").strip()
    return [f.strip() for f in raw.split(",") if f.strip()] or None


def _limit_from_env():
    return int(os.environ.get("ARGO_EEZ_FLOAT_LIMIT", "").strip() or 0) or None


@task(name="discover-eez-floats", cache_policy=NO_CACHE)
def discover():
    logger = get_run_logger()
    pairs = eez.floats_in_region(eez.fetch_index(GDAC_URL), eez.load_polygon())
    counts = {dac: len(w) for dac, w in eez.group_by_dac(pairs).items()}
    logger.info(f"{len(pairs)} non-MEDS float(s) have profiles in the Canadian EEZ: {counts}")
    return pairs


@task(name="download-eez-profiles", cache_policy=NO_CACHE)
def download(pairs, wanted=None, limit=None):
    logger = get_run_logger()
    dac_of = {wmo: dac for dac, wmo in pairs}
    selected = argo_download.select_floats([wmo for _, wmo in pairs], wanted=wanted, limit=limit)
    logger.info(f"Mirroring {len(selected)} float(s)")
    for dac, wmos in eez.group_by_dac((dac_of[w], w) for w in selected).items():
        argo_download.download_profiles(wmos, NC_DIR, base_url=GDAC_URL,
                                        dac_path=f"dac/{dac}", logger=logger)
    return NC_DIR


@task(name="publish", cache_policy=NO_CACHE)
def publish():
    logger = get_run_logger()
    return publish_files(sorted(NC_DIR.glob("*_prof.nc")), DATASET_NAME,
                         pipeline="argo_eez", skip_unchanged=True, logger=logger)


@flow(name="argo-eez-pipeline")
def argo_eez_pipeline():
    logger = get_run_logger()
    logger.info("🛟 Starting Argo in Canadian waters (other DACs) pipeline")
    download(discover(), wanted=_floats_from_env(), limit=_limit_from_env())
    published = publish()
    logger.info(f"✅ Argo EEZ pipeline complete ({published} floats published)")
    return published


def main(run_now=False):
    if run_now or os.environ.get("ARGO_EEZ_RUN_NOW"):
        argo_eez_pipeline()
        return
    argo_eez_pipeline.serve(name="argo-eez-daily", cron=CRON)


if __name__ == "__main__":
    main()
