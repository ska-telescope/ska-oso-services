import logging

from fastapi import APIRouter
from ska_aaa_authhelpers import Role
from ska_ost_osd.osd.common.constant import Telescope
from ska_ost_osd.osd.views.odt import LowSubarray as OSDLowSubarray

from ska_oso_services.common.auth import Permissions, Scope
from ska_oso_services.common.itfmapper import SubarrayDetail, get_itf_subarrays
from ska_oso_services.common.layoutmapper import get_low_station_labels
from ska_oso_services.common.osdmapper import (
    LOW_ITF_TELESCOPE_IDS,
    Configuration,
    LowTelescopeConfiguration,
    Receptor,
    configuration_from_osd,
    itf_configuration_from_osd,
    itf_osd_subarrays,
    itf_telescope_id,
    labelled_subarray,
)
from ska_oso_services.validation.model import ValidationIssue, ValidationIssueType

LOGGER = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/configuration",
    summary="Get static configuration data used by the ODT UI for each telescope, sourced from "
    "the OSD, the telescope model Low layout and the SKA Low ITF telescope model data.",
    dependencies=[Permissions(roles={Role.ANY}, scopes=Scope)],
)
def configuration_get() -> Configuration:
    LOGGER.debug("GET /configuration")
    configuration = configuration_from_osd()
    # The SKA Low station labels and ITF subarray details are added on each
    # request, so that a failure to retrieve them is retried on a later request.
    itf_subarrays, issues = _itf_subarrays_with_telescopes(get_itf_subarrays())
    issues += _stations_not_in_receptors(itf_subarrays)

    return configuration.model_copy(
        update={
            "ska_low": _with_low_station_labels(configuration.ska_low),
            **{itf_telescope_id(detail.name): _itf_telescope(detail) for detail in itf_subarrays},
            "issues": configuration.issues + issues,
        }
    )


def _itf_subarrays_with_telescopes(
    itf_subarrays: list[SubarrayDetail],
) -> tuple[list[SubarrayDetail], list[ValidationIssue]]:
    """
    Separates the ITF subarrays that the Configuration has a telescope for from
    those it does not, which are reported as issues rather than returned.
    """
    known = [
        detail
        for detail in itf_subarrays
        if itf_telescope_id(detail.name) in LOW_ITF_TELESCOPE_IDS
    ]
    issues = [
        ValidationIssue(
            message=f"The '{detail.name}' telescope in the SKA Low ITF TMData is not one of the "
            f"ODT configuration telescopes {LOW_ITF_TELESCOPE_IDS}, so it has been omitted.",
            level=ValidationIssueType.WARNING,
        )
        for detail in itf_subarrays
        if detail not in known
    ]
    for issue in issues:
        LOGGER.warning(issue.message)
    return known, issues


def _with_low_station_labels(ska_low: LowTelescopeConfiguration) -> LowTelescopeConfiguration:
    """
    Labels the SKA Low stations from the SKA Low layout. A station without a
    label keeps its id as its label.
    """
    labels = get_low_station_labels()
    return ska_low.model_copy(
        update={
            "subarrays": [
                subarray.model_copy(
                    update={
                        "receptors": [
                            Receptor(id=receptor.id, label=labels.get(receptor.id, receptor.label))
                            for receptor in subarray.receptors
                        ]
                    }
                )
                for subarray in ska_low.subarrays
            ]
        }
    )


def _itf_telescope(detail: SubarrayDetail) -> LowTelescopeConfiguration:
    """
    The configuration of an ITF telescope: its OSD configuration, with its
    stations as the receptors of its subarrays, labelled from the TMData.
    """
    telescope_id = itf_telescope_id(detail.name)
    osd_subarrays, shared = itf_osd_subarrays(Telescope.SKA_LOW, telescope_id)
    labels = {station.id: station.label for station in detail.allowed_stations}
    configuration = itf_configuration_from_osd(Telescope.SKA_LOW, telescope_id, detail.name)
    return configuration.model_copy(
        update={
            "subarrays": [
                labelled_subarray(
                    subarray, _allowed_receptor_ids(subarray, shared, detail), labels
                )
                for subarray in osd_subarrays
            ]
        }
    )


def _allowed_receptor_ids(
    subarray: OSDLowSubarray, shared: bool, detail: SubarrayDetail
) -> list[int]:
    """
    any ITF station missing from the OSD is added, based on the ITF's allowed stations,
    so that a mismatch between the two sources does not prevent the station being used.
    """
    station_ids = list(dict.fromkeys(station.id for station in detail.allowed_stations))
    if shared:
        return station_ids
    receptor_ids = list(subarray.receptors)
    receptor_ids.extend(station_id for station_id in station_ids if station_id not in receptor_ids)
    return receptor_ids


def _stations_not_in_receptors(itf_subarrays: list[SubarrayDetail]) -> list[ValidationIssue]:
    """
    Checks the stations of each ITF against the OSD receptors of its subarrays.
    """
    issues = []
    for detail in itf_subarrays:
        telescope_id = itf_telescope_id(detail.name)
        osd_subarrays, _ = itf_osd_subarrays(Telescope.SKA_LOW, telescope_id)
        for index, subarray in enumerate(osd_subarrays):
            receptors = set(subarray.receptors)
            unknown_ids = [
                station.id for station in detail.allowed_stations if station.id not in receptors
            ]
            if unknown_ids:
                issues.append(
                    _station_issue(
                        subarray,
                        detail,
                        unknown_ids,
                        f"$.{telescope_id}.subarrays[{index}].receptors",
                    )
                )
    return issues


def _station_issue(
    subarray: OSDLowSubarray, detail: SubarrayDetail, unknown_ids: list[int], field: str
) -> ValidationIssue:
    return ValidationIssue(
        message=f"The allowed stations {unknown_ids} of the '{detail.name}' telescope are "
        f"not in the OSD receptors of the '{subarray.name}' subarray. They have been added "
        "to its receptors, but may fail validation against it.",
        field=field,
        level=ValidationIssueType.WARNING,
    )
