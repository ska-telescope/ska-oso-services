import shutil
from pathlib import Path
from unittest import mock

import pytest

import ska_oso_services.settings as settings_module
from ska_oso_services.common import itfmapper
from ska_oso_services.common.itfmapper import Station, SubarrayDetail, get_itf_subarrays
from ska_oso_services.settings import get_settings
from ska_oso_services.validation.model import ValidationIssue, ValidationIssueType

ITF_TMDATA_DIR = Path(__file__).parents[2] / "tmdata_itf"


@pytest.fixture(autouse=True)
def clear_itf_cache():
    itfmapper.low_itf_tmdata.cache_clear()
    yield
    itfmapper.low_itf_tmdata.cache_clear()


def _settings_with_low_itf_tmdata(value):
    return mock.patch.object(
        settings_module,
        "SETTINGS",
        get_settings().model_copy(update={"low_itf_tmdata": value}),
    )


def test_get_itf_subarrays_returns_a_subarray_for_each_environment():
    result, _ = get_itf_subarrays()

    assert result == [
        SubarrayDetail(
            name="SKA-Low-ITF-CI",
            allowed_stations=[
                Station(id=51, label="ci5-1"),
                Station(id=52, label="ci5-2"),
            ],
        ),
        SubarrayDetail(
            name="SKA-Low-ITF-EM",
            allowed_stations=[
                Station(id=31, label="em3-1"),
                Station(id=32, label="em3-2"),
                Station(id=41, label="em4-1"),
                Station(id=42, label="em4-2"),
            ],
        ),
    ]


def test_get_itf_subarrays_caches_successful_result():
    get_itf_subarrays()

    with mock.patch.object(itfmapper, "TMData") as mock_tmdata:
        result, _ = get_itf_subarrays()

    mock_tmdata.assert_not_called()
    assert len(result) == 2


def test_get_itf_subarrays_returns_empty_list_without_env():
    with _settings_with_low_itf_tmdata(None):
        with mock.patch.object(itfmapper, "TMData") as mock_tmdata:
            result, _ = get_itf_subarrays()

    mock_tmdata.assert_not_called()
    assert result == []


def test_get_itf_subarrays_returns_empty_list_for_bad_source(tmp_path):
    with _settings_with_low_itf_tmdata(f"file://{tmp_path}/does-not-exist"):
        assert get_itf_subarrays() == ([], [])


def test_get_itf_subarrays_returns_empty_list_for_missing_files(tmp_path):
    with _settings_with_low_itf_tmdata(f"file://{tmp_path}"):
        assert get_itf_subarrays() == ([], [])


def test_get_itf_subarrays_does_not_cache_failure():
    with mock.patch.object(itfmapper, "TMData", side_effect=RuntimeError("unreachable")):
        assert get_itf_subarrays() == ([], [])

    assert len(get_itf_subarrays()[0]) == 2


def test_get_itf_subarrays_discovers_new_environments(tmp_path):
    shutil.copytree(ITF_TMDATA_DIR, tmp_path, dirs_exist_ok=True)
    new_environment = tmp_path / "new"
    new_environment.mkdir()
    (new_environment / "array.yaml").write_text(
        "platform:\n  array:\n    name: SKA-Low-ITF-NEW\n    stations:\n    - new6-1\n"
    )
    (new_environment / "stations.yaml").write_text(
        "platform:\n  stations:\n    new6-1:\n      id: 61\n"
    )

    with _settings_with_low_itf_tmdata(f"file://{tmp_path}"):
        result, _ = get_itf_subarrays()

    assert [subarray.name for subarray in result] == [
        "SKA-Low-ITF-CI",
        "SKA-Low-ITF-EM",
        "SKA-Low-ITF-NEW",
    ]
    assert result[-1].allowed_stations == [Station(id=61, label="new6-1")]


def test_get_itf_subarrays_ignores_directories_that_are_not_environments(tmp_path):
    shutil.copytree(ITF_TMDATA_DIR, tmp_path, dirs_exist_ok=True)
    # No stations.yaml alongside the array.yaml
    (tmp_path / "incomplete").mkdir()
    shutil.copy(ITF_TMDATA_DIR / "em" / "array.yaml", tmp_path / "incomplete" / "array.yaml")
    # Files nested below the top level directories
    shutil.copytree(ITF_TMDATA_DIR / "em", tmp_path / "other" / "nested")

    with _settings_with_low_itf_tmdata(f"file://{tmp_path}"):
        result, _ = get_itf_subarrays()

    assert [subarray.name for subarray in result] == ["SKA-Low-ITF-CI", "SKA-Low-ITF-EM"]


def test_get_itf_subarrays_omits_a_malformed_environment(tmp_path):
    shutil.copytree(ITF_TMDATA_DIR, tmp_path, dirs_exist_ok=True)
    (tmp_path / "em" / "stations.yaml").write_text("platform:\n  stations: {}\n")

    with _settings_with_low_itf_tmdata(f"file://{tmp_path}"):
        result, issues = get_itf_subarrays()

    assert [subarray.name for subarray in result] == ["SKA-Low-ITF-CI"]
    assert issues == [
        ValidationIssue(
            message="The 'em' environment in the SKA Low ITF TMData could not be read "
            "(ValueError: the stations ['em3-1', 'em3-2', 'em4-1', 'em4-2'] in em/array.yaml "
            "are not in em/stations.yaml), so its telescope has been omitted.",
            level=ValidationIssueType.WARNING,
        )
    ]


def test_get_itf_subarrays_reports_an_unreadable_environment(tmp_path):
    shutil.copytree(ITF_TMDATA_DIR, tmp_path, dirs_exist_ok=True)
    (tmp_path / "ci" / "array.yaml").write_text("platform: {}\n")

    with _settings_with_low_itf_tmdata(f"file://{tmp_path}"):
        result, issues = get_itf_subarrays()

    assert [subarray.name for subarray in result] == ["SKA-Low-ITF-EM"]
    assert issues == [
        ValidationIssue(
            message="The 'ci' environment in the SKA Low ITF TMData could not be read "
            "(KeyError: 'array'), so its telescope has been omitted.",
            level=ValidationIssueType.WARNING,
        )
    ]
