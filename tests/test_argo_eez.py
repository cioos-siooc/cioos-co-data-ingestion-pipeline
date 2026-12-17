#!/usr/bin/env python3
"""
Offline tests for picking other-DAC Argo floats inside the Canadian EEZ from a
small committed GDAC-index fixture.

ARGO_TEST_NETWORK=1 also reads the real GDAC index (~60 MB).
"""

import os
from pathlib import Path

import pandas as pd
import pytest

from cioos_ingest.argo import eez

FIXTURE = Path(__file__).parent / "fixtures" / "argo" / "index_sample.txt.gz"


def test_floats_in_region():
    pairs = eez.floats_in_region(eez.read_index(FIXTURE), eez.load_polygon())
    # 1900001 (Gulf of Guinea) and 1900003 (99999 sentinel / blank position) are
    # outside; 4902674 is inside but MEDS
    assert pairs == [("aoml", "1900002"), ("bodc", "3901234"), ("coriolis", "6902999")]


def test_floats_in_region_keeps_meds_when_not_excluded():
    pairs = eez.floats_in_region(eez.read_index(FIXTURE), eez.load_polygon(), exclude_dacs=())
    assert ("meds", "4902674") in pairs


def test_with_sprof():
    sprof_index = pd.DataFrame({"file": ["coriolis/6902999/profiles/SD6902999_001.nc",
                                         "aoml/7777777/profiles/SR7777777_001.nc"]})
    pairs = [("aoml", "1900002"), ("bodc", "3901234"), ("coriolis", "6902999")]
    assert eez.with_sprof(pairs, sprof_index) == [("coriolis", "6902999")]


def test_group_by_dac():
    pairs = [("aoml", "1"), ("coriolis", "2"), ("aoml", "3")]
    assert eez.group_by_dac(pairs) == {"aoml": ["1", "3"], "coriolis": ["2"]}


@pytest.mark.skipif(not os.environ.get("ARGO_TEST_NETWORK"),
                    reason="set ARGO_TEST_NETWORK=1 to read the live GDAC index")
def test_live_index():
    pairs = eez.floats_in_region(eez.fetch_index("https://data-argo.ifremer.fr"),
                                 eez.load_polygon())
    assert len(pairs) > 300
    assert not any(dac == "meds" for dac, _ in pairs)
