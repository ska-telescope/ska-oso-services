"""
This module retrieves the SKA Low ITF array definitions from TMData and converts
them into the subarray information needed by the application. It uses the
ska_telmodel_client library to access TMData.

The ITF data is supplementary to the configuration sourced from the OSD, so a
missing or unreachable source results in an empty list rather than an error.
"""

import logging
from functools import cache

from ska_telmodel_client import TMData

from ska_oso_services.common.model import AppModel
from ska_oso_services.settings import get_settings
from ska_oso_services.validation.model import ValidationIssue, ValidationIssueType

LOGGER = logging.getLogger(__name__)

# Each ITF environment (e.g. em, ci) has its own top level directory in the TMData
# which contains these files
ARRAY_FILE = "array.yaml"
STATIONS_FILE = "stations.yaml"


class Station(AppModel):
    id: int
    label: str


class SubarrayDetail(AppModel):
    name: str
    allowed_stations: list[Station]


@cache
def low_itf_tmdata() -> TMData | None:
    """
    The TMData of the SKA Low ITFs, read from the source in LOW_ITF_TMDATA, once per process.
    A change to LOW_ITF_TMDATA, or to the data it refers to, needs a restart.
    A failure to read it is not cached, so it is tried again on the next call.
    """
    tmdata_path = get_settings().low_itf_tmdata
    return TMData([tmdata_path], update=True) if tmdata_path else None


def get_itf_subarrays() -> tuple[list[SubarrayDetail], list[ValidationIssue]]:
    """
    Fetches the SKA Low ITF subarrays and their allowed stations from the TMData.

    Each top level directory in the TMData that contains an array.yaml and
    stations.yaml is treated as an ITF environment, so new environments are
    picked up without a code change.

    :return: A subarray for each ITF environment that could be parsed, and a
        warning for each that could not. Both are empty if the LOW_ITF_TMDATA
        source is not set or the data could not be retrieved.
    """
    try:
        tmdata = low_itf_tmdata()
        if tmdata is None:
            return [], []
        keys = set(tmdata)
    except Exception:  # the TMData backends raise a wide range of errors
        LOGGER.warning(
            "Unable to retrieve SKA Low ITF subarrays from TMData source %s.",
            get_settings().low_itf_tmdata,
            exc_info=True,
        )
        return [], []

    environments = sorted(
        key.split("/")[0]
        for key in keys
        if key.count("/") == 1
        and key.endswith(f"/{ARRAY_FILE}")
        and f"{key.split('/')[0]}/{STATIONS_FILE}" in keys
    )

    subarrays = []
    issues = []
    for environment in environments:
        try:
            subarrays.append(_get_itf_subarray(tmdata, environment))
        except Exception as err:  # one malformed environment should not hide the others
            LOGGER.warning(
                "Unable to parse the SKA Low ITF '%s' environment from TMData. "
                "It will be omitted from the configuration.",
                environment,
                exc_info=True,
            )
            issues.append(
                ValidationIssue(
                    message=f"The '{environment}' environment in the SKA Low ITF TMData could "
                    f"not be read ({type(err).__name__}: {err}), so its telescope has been "
                    "omitted.",
                    level=ValidationIssueType.WARNING,
                )
            )
    return subarrays, issues


def _get_itf_subarray(tmdata: TMData, environment: str) -> SubarrayDetail:
    array = tmdata[f"{environment}/{ARRAY_FILE}"].get_dict()["platform"]["array"]
    stations = tmdata[f"{environment}/{STATIONS_FILE}"].get_dict()["platform"]["stations"]

    missing = [label for label in array["stations"] if label not in stations]
    if missing:
        raise ValueError(
            f"the stations {missing} in {environment}/{ARRAY_FILE} are not in "
            f"{environment}/{STATIONS_FILE}"
        )

    return SubarrayDetail(
        name=array["name"],
        allowed_stations=[
            Station(id=stations[label]["id"], label=label) for label in array["stations"]
        ],
    )
