"""
This module retrieves the SKA Low station labels, e.g. S8-1 for station 345,
from the SKA Low layout in TMData. It uses the ska_telmodel_client library to
access TMData.

The labels are supplementary to the configuration sourced from the OSD, which
gives only the station ids, so a missing or unreachable source results in no
labels rather than an error, and the stations are labelled by their ids.
"""

import logging
from functools import cache

# TODO: Remove the GitLab dependency once TMData wraps all GitLab errors.
from gitlab.exceptions import GitlabError
from ska_telmodel_client import TMData

from ska_oso_services.settings import get_settings

LOGGER = logging.getLogger(__name__)

LOW_LAYOUT_FILE = "instrument/ska1_low/layout/low-layout.json"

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


@cache
def low_layout_tmdata() -> TMData | None:
    """
    The TMData of the SKA Low layout, read from the source in LOW_LAYOUT_TMDATA.

    It is read once per process, so a change to LOW_LAYOUT_TMDATA, or to the data it refers to,
    needs a restart. A failure to read it is not cached, so it is tried again
    on the next call.
    """
    tmdata_path = get_settings().low_layout_tmdata
    return TMData([tmdata_path], update=True) if tmdata_path else None


def get_low_station_labels() -> dict[int, str]:
    """
    Fetches the label of each SKA Low station from the SKA Low layout.

    :return: The labels by station id, or an empty dict if the LOW_LAYOUT_TMDATA
        source is not set or the layout could not be retrieved.
    """
    try:
        tmdata = low_layout_tmdata()
        if tmdata is None:
            return {}
        layout = tmdata[LOW_LAYOUT_FILE].get_dict()
        return {
            receptor["station_id"]: receptor["station_label"] for receptor in layout["receptors"]
        }
    except _TMDATA_LOOKUP_ERRORS:
        LOGGER.warning(
            "Unable to retrieve the SKA Low station labels from %s in TMData source %s. "
            "The stations will be labelled by their ids.",
            LOW_LAYOUT_FILE,
            get_settings().low_layout_tmdata,
            exc_info=True,
        )
        return {}
