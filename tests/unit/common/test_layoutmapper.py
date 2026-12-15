from unittest import mock
from urllib.error import URLError

import pytest
import requests
from gitlab.exceptions import GitlabAuthenticationError

import ska_oso_services.settings as settings_module
from ska_oso_services.common import layoutmapper
from ska_oso_services.common.layoutmapper import get_low_station_labels
from ska_oso_services.settings import get_settings


@pytest.fixture(autouse=True)
def clear_label_cache():
    layoutmapper._CACHE.clear()
    yield
    layoutmapper._CACHE.clear()


def _settings_with_low_layout_tmdata(value):
    return mock.patch.object(
        settings_module,
        "SETTINGS",
        get_settings().model_copy(update={"low_layout_tmdata": value}),
    )


def test_get_low_station_labels_returns_the_label_of_each_station():
    labels = get_low_station_labels()

    assert labels[345] == "S8-1"
    assert labels[431] == "S10-3"
    assert labels[51] == "C51"


def test_get_low_station_labels_caches_successful_result():
    get_low_station_labels()

    with mock.patch.object(layoutmapper, "TMData") as mock_tmdata:
        labels = get_low_station_labels()

    mock_tmdata.assert_not_called()
    assert labels[345] == "S8-1"


def test_get_low_station_labels_returns_no_labels_when_source_is_not_set():
    with (
        _settings_with_low_layout_tmdata(None),
        mock.patch.object(layoutmapper, "TMData") as mock_tmdata,
    ):
        assert get_low_station_labels() == {}

    mock_tmdata.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        ValueError("invalid source"),
        KeyError("no such file"),
        TypeError("unexpected structure"),
        RuntimeError("unreachable"),
        URLError("unreachable"),
        requests.ConnectionError("unreachable"),
        GitlabAuthenticationError("unauthorised"),
    ],
)
def test_get_low_station_labels_returns_no_labels_when_source_is_unavailable(error):
    with mock.patch.object(layoutmapper, "TMData", side_effect=error):
        assert get_low_station_labels() == {}


def test_get_low_station_labels_raises_unexpected_errors():
    with (
        mock.patch.object(layoutmapper, "TMData", side_effect=AttributeError("bug")),
        pytest.raises(AttributeError),
    ):
        get_low_station_labels()


def test_get_low_station_labels_waits_before_retrying_an_unavailable_source():
    with mock.patch.object(
        layoutmapper, "TMData", side_effect=RuntimeError("unreachable")
    ) as mock_tmdata:
        get_low_station_labels()
        get_low_station_labels()

    mock_tmdata.assert_called_once()


def test_get_low_station_labels_retries_after_the_retry_interval():
    with mock.patch.object(layoutmapper, "TMData", side_effect=RuntimeError("unreachable")):
        get_low_station_labels()

    layoutmapper._CACHE.retry_after = 0.0

    assert get_low_station_labels()[345] == "S8-1"
