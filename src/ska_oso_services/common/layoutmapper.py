"""
This module retrieves the SKA Low station labels, e.g. S8-1 for station 345,
from the SKA Low layout in TMData. It uses the ska_telmodel_client library to
access TMData.

The labels are supplementary to the configuration sourced from the OSD, which
gives only the station ids, so a missing or unreachable source results in no
labels rather than an error, and the stations are labelled by their ids.
"""

import logging
import time

# TODO: Remove the GitLab dependency once TMData wraps all GitLab errors.
from gitlab.exceptions import GitlabError
from ska_telmodel_client import TMData

from ska_oso_services.settings import get_settings

LOGGER = logging.getLogger(__name__)

LOW_LAYOUT_FILE = "instrument/ska1_low/layout/low-layout.json"

# How long to wait after a failed lookup before trying the TMData source again,
# so that an unreachable source does not slow down every request.
RETRY_INTERVAL_SECONDS = 300

# The errors that mean the value could not be retrieved from TMData
_TMDATA_LOOKUP_ERRORS = (
    # invalid source or key
    ValueError,
    # Layout or key missing
    KeyError,
    # unexpected structure
    TypeError,
    # GitLab error (wrapped by TMData)
    RuntimeError,
    # Network errors from urllib and requests, and cache file errors
    OSError,
    # GitLab errors (currently not wrapped by TMData)
    GitlabError,
)


class _LabelCache:
    """
    Holds the loaded labels, which are kept once loaded. After a failed load
    the source is tried again on a later call, at most once per retry interval.
    """

    def __init__(self):
        self.labels: dict[int, str] | None = None
        self.retry_after: float = 0.0

    def clear(self):
        self.labels = None
        self.retry_after = 0.0


_CACHE = _LabelCache()


def get_low_station_labels() -> dict[int, str]:
    """
    Fetches the label of each SKA Low station from the SKA Low layout.

    :return: The labels by station id, or an empty dict if the LOW_LAYOUT_TMDATA
        source is not set or the layout has not been retrieved.
    """
    if _CACHE.labels is not None:
        return _CACHE.labels

    tmdata_path = get_settings().low_layout_tmdata
    if not tmdata_path or time.monotonic() < _CACHE.retry_after:
        return {}

    _CACHE.retry_after = time.monotonic() + RETRY_INTERVAL_SECONDS
    try:
        layout = TMData([tmdata_path], update=True)[LOW_LAYOUT_FILE].get_dict()
        labels = {
            receptor["station_id"]: receptor["station_label"] for receptor in layout["receptors"]
        }
    except _TMDATA_LOOKUP_ERRORS:
        LOGGER.warning(
            "Unable to retrieve the SKA Low station labels from %s in TMData source %s. "
            "The stations will be labelled by their ids.",
            LOW_LAYOUT_FILE,
            tmdata_path,
            exc_info=True,
        )
        return {}

    _CACHE.labels = labels
    return labels
