#!/usr/bin/env python3
"""
Prefect entrypoint for the Argo Canada (MEDS GDAC) pipeline.

Scheduled batch flow, same shape as the MEDS buoy pipeline: mirror the
aggregated ``<WMO>_prof.nc`` files from the GDAC's ``dac/meds/`` tree, then
publish them to the PUBLISH_URL destination as ARGO_MEDS (default: the CIOOS
Juno buoy bucket; see cioos_ingest.publish). ``main()`` serves
the flow on a daily cron; set ``ARGO_RUN_NOW=1`` to run once and exit.

No fix step is needed: the GDAC NetCDF is already CF-compliant Argo format —
all reshaping for CIOOS/CDE happens in the ERDDAP fragment's addAttributes
(see datasets.d/DFO_MEDS_ARGO.xml in cioos-co-erddap).

Paths default to the in-container mounts (see docker-compose.yml) but fall back
to repo-relative dirs so a local ``uv run cioos-ingest argo`` works too.
"""

import os
from pathlib import Path

from prefect import flow, task
from prefect.cache_policies import NO_CACHE
from prefect.logging import get_run_logger

from cioos_ingest.argo import download as argo_download
from cioos_ingest.publish import publish_files

# --- configuration (env-overridable) ----------------------------------------
DATA_DIR = Path(os.environ.get("ARGO_DATA_DIR", "data"))
DATASET_NAME = os.environ.get("ARGO_DATASET_NAME", "ARGO_MEDS")
CRON = os.environ.get("ARGO_CRON", "0 7 * * *")  # daily at 07:00
GDAC_URL = os.environ.get("ARGO_GDAC_URL", argo_download.GDAC_URL)

NC_DIR = DATA_DIR / "nc"

# Demo default: 10 floats. Set ARGO_FLOAT_LIMIT=0 to mirror the whole MEDS DAC
# (~900 floats, several GB); ARGO_FLOATS takes precedence over the limit.
DEFAULT_FLOAT_LIMIT = 10


def _floats_from_env():
    """Optional ARGO_FLOATS='4902674,4902530' allowlist for dev runs."""
    raw = os.environ.get("ARGO_FLOATS", "").strip()
    return [f.strip() for f in raw.split(",") if f.strip()] or None


def _limit_from_env():
    raw = os.environ.get("ARGO_FLOAT_LIMIT", "").strip()
    if raw == "":
        return DEFAULT_FLOAT_LIMIT
    return int(raw) or None  # 0 -> None -> all floats


@task(name="download-argo-profiles", cache_policy=NO_CACHE)
def download(wanted=None, limit=None):
    logger = get_run_logger()
    float_ids = argo_download.list_float_ids(base_url=GDAC_URL)
    logger.info(f"GDAC lists {len(float_ids)} MEDS float(s) at {GDAC_URL}")
    selected = argo_download.select_floats(float_ids, wanted=wanted, limit=limit)
    logger.info(f"Mirroring {len(selected)} float(s)")
    argo_download.download_profiles(selected, NC_DIR, base_url=GDAC_URL, logger=logger)
    return NC_DIR


@task(name="publish", cache_policy=NO_CACHE)
def publish():
    logger = get_run_logger()
    # skip_unchanged avoids re-uploading floats the GDAC didn't update. On
    # object storage there is no source mtime, so the check degrades to
    # size-only (see cioos_ingest.publish).
    return publish_files(sorted(NC_DIR.glob("*_prof.nc")), DATASET_NAME,
                         pipeline="argo", skip_unchanged=True, logger=logger)


@flow(name="argo-meds-pipeline")
def argo_pipeline():
    logger = get_run_logger()
    logger.info("🛟 Starting Argo Canada (MEDS GDAC) pipeline")
    wanted = _floats_from_env()
    limit = _limit_from_env()
    if wanted:
        logger.info(f"Float allowlist active: {wanted}")
    elif limit:
        logger.info(f"Float limit active: first {limit} floats (demo default)")
    download(wanted=wanted, limit=limit)
    published = publish()
    logger.info(f"✅ Argo MEDS pipeline complete ({published} floats published)")
    return published


def main(run_now=False):
    if run_now or os.environ.get("ARGO_RUN_NOW"):
        argo_pipeline()
        return
    # Register a daily deployment and keep the container alive. The first run
    # happens at the next cron tick; trigger a run from the Prefect UI to
    # populate immediately.
    # pause_on_shutdown=False: a redeploy must not pause the schedule (serve()
    # never resumes it on start); a pause set from the Prefect UI is kept.
    argo_pipeline.serve(name="argo-meds-daily", cron=CRON, pause_on_shutdown=False)


if __name__ == "__main__":
    main()
