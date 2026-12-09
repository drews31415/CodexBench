"""Public check for geopandas issue: Make `GeoDataFrame._to_geo` "public".

The issue text does not name the public API, so this file carries one test
promoted from the upstream fix's tests (source: F2P_PROMOTED).
Issue: "So we can get string representation of GeoDataFrame but not dictionary."
"""
from geopandas import read_file


def test_aah_promoted(nybb_filename):
    df = read_file(nybb_filename)
    geo = df.to_geo_dict(na="null", show_bbox=True)
    assert "bbox" in geo.keys()
    assert len(geo["bbox"]) == 4
    assert isinstance(geo["bbox"], tuple)
    for feature in geo["features"]:
        assert "bbox" in feature.keys()
