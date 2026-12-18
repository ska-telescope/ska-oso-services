from unittest import mock

from ska_oso_pdm import TelescopeType
from ska_ost_osd.osd.common.constant import Telescope
from ska_ost_osd.osd.views.odt import LowFrequencyBand

from ska_oso_services.common import itfmapper
from ska_oso_services.common.itfmapper import Station, SubarrayDetail
from ska_oso_services.common.osdmapper import (
    Configuration,
    LowTelescopeConfiguration,
    MidTelescopeConfiguration,
    Receptor,
    configuration_from_osd,
    itf_osd_subarrays,
)
from ska_oso_services.odt.api import configuration as configuration_api
from ska_oso_services.odt.api.configuration import configuration_get
from ska_oso_services.validation.model import ValidationIssue, ValidationIssueType


def test_configuration_get():
    """
    This isn't really a unit test as it actually calls the OSD. Mocking out the
    OSD and returning the same data structure seems more effort than it is worth
    currently. As the OSD becomes better typed with the conversion to FastAPI
    as our use case expands, we can rethink these tests.
    """

    response = configuration_get()

    assert isinstance(response, Configuration)
    assert list(_telescopes(response)) == [
        "ska_mid",
        "ska_mid_itf",
        "ska_low",
        "ska_low_itf_ci",
        "ska_low_itf_em",
    ]
    ska_mid = response.ska_mid
    ska_low = response.ska_low
    assert ska_low.frequency_band == LowFrequencyBand(
        min_frequency_hz=50e6,
        max_frequency_hz=350e6,
        min_coarse_channel=64,
        max_coarse_channel=447,
        coarse_channel_width_hz=781250.0,
        number_continuum_channels_per_coarse_channel=144,
        number_zoom_channels_per_coarse_channel=432,
        number_pst_channels_per_coarse_channel=216,
        number_pss_channels_per_coarse_channel=54,
    )
    assert len(ska_mid.frequency_band) == 6
    assert len(ska_mid.frequency_band[-1].band5b_subbands) == 3
    assert [subarray.name for subarray in ska_mid.subarrays] == ["AA0.5", "AA1", "AA2"]
    assert [subarray.name for subarray in ska_low.subarrays] == ["AA0.5", "AA1", "AA2", "AA2_SV"]


def test_configuration_get_gives_each_telescope_its_telescope_type():
    response = configuration_get()

    assert {
        telescope_id: (type(telescope), telescope.telescope_type, telescope.name)
        for telescope_id, telescope in _telescopes(response).items()
    } == {
        "ska_mid": (MidTelescopeConfiguration, TelescopeType.SKA_MID, "SKA Mid"),
        "ska_mid_itf": (MidTelescopeConfiguration, TelescopeType.SKA_MID, "SKA-Mid-ITF"),
        "ska_low": (LowTelescopeConfiguration, TelescopeType.SKA_LOW, "SKA Low"),
        "ska_low_itf_ci": (LowTelescopeConfiguration, TelescopeType.SKA_LOW, "SKA-Low-ITF-CI"),
        "ska_low_itf_em": (LowTelescopeConfiguration, TelescopeType.SKA_LOW, "SKA-Low-ITF-EM"),
    }


def test_configuration_get_response_is_read_back_as_the_same_telescopes():
    response = configuration_get()

    assert Configuration.model_validate(response.model_dump(mode="json")) == response


def test_configuration_get_gives_each_itf_telescope_only_its_own_labelled_stations():
    """
    The ITF telescopes share the OSD Low_ITF subarray, so each has only its own
    stations, not every receptor of the shared subarray.
    """
    response = configuration_get()

    assert _receptors(response, "ska_low_itf_ci") == [51, 52]
    assert _expanded_receptors(response, "ska_low_itf_ci") == [
        Receptor(id=51, label="ci5-1"),
        Receptor(id=52, label="ci5-2"),
    ]
    assert _receptors(response, "ska_low_itf_em") == [31, 32, 41, 42]
    assert _expanded_receptors(response, "ska_low_itf_em") == [
        Receptor(id=31, label="em3-1"),
        Receptor(id=32, label="em3-2"),
        Receptor(id=41, label="em4-1"),
        Receptor(id=42, label="em4-2"),
    ]


def test_configuration_get_adds_itf_stations_missing_from_its_own_osd_subarray_to_expanded():
    """
    Once the OSD has a telescope for an ITF, its subarray's receptors are the
    ITF's own, so they are kept, and any ITF station missing from them is added
    to the expanded receptors.
    """
    (osd_subarray,), _ = itf_osd_subarrays(Telescope.SKA_LOW, "ska_low_itf_ci")
    own_subarray = osd_subarray.model_copy(update={"receptors": [51, 60]})

    with mock.patch.object(
        configuration_api, "itf_osd_subarrays", return_value=([own_subarray], False)
    ):
        response = configuration_get()

    assert _receptors(response, "ska_low_itf_ci") == [51, 60]
    assert _expanded_receptors(response, "ska_low_itf_ci") == [
        Receptor(id=51, label="ci5-1"),
        Receptor(id=60, label="60"),
        Receptor(id=52, label="ci5-2"),
    ]


def test_configuration_get_gives_the_itf_telescopes_the_osd_low_itf_subarray():
    response = configuration_get()
    (osd_subarray,), _ = itf_osd_subarrays(Telescope.SKA_LOW, "ska_low_itf_ci")

    itf_subarray = response.ska_low_itf_ci.subarrays[0]
    assert itf_subarray.model_dump(
        exclude={"receptors", "expanded_receptors"}
    ) == osd_subarray.model_dump(exclude={"receptors"})
    # The rest of an ITF telescope's configuration is SKA Low's
    assert response.ska_low_itf_ci.constraints == (response.ska_low.constraints)


def test_configuration_get_gives_the_mid_itf_telescope_the_osd_mid_itf_subarray():
    response = configuration_get()
    (osd_subarray,), shared = itf_osd_subarrays(Telescope.SKA_MID, "ska_mid_itf")

    assert shared
    mid_itf = response.ska_mid_itf
    assert [subarray.name for subarray in mid_itf.subarrays] == ["Mid_ITF"]
    assert mid_itf.subarrays[0].receptors == osd_subarray.receptors
    assert [
        receptor.id for receptor in mid_itf.subarrays[0].expanded_receptors
    ] == osd_subarray.receptors
    # The rest of the Mid ITF telescope's configuration is SKA Mid's
    ska_mid = response.ska_mid
    assert mid_itf.frequency_band == ska_mid.frequency_band
    assert mid_itf.spfrx_defaults == ska_mid.spfrx_defaults


def test_configuration_get_labels_low_stations_from_the_low_layout():
    response = configuration_get()

    ska_low = response.ska_low
    assert ska_low.subarrays[0].receptors == [345, 350, 352, 431]
    assert ska_low.subarrays[0].expanded_receptors == [
        Receptor(id=345, label="S8-1"),
        Receptor(id=350, label="S8-6"),
        Receptor(id=352, label="S9-2"),
        Receptor(id=431, label="S10-3"),
    ]
    assert all(
        receptor.label != str(receptor.id)
        for subarray in ska_low.subarrays
        for receptor in subarray.expanded_receptors
    )


def test_configuration_get_labels_itf_stations_from_their_itf_not_the_low_layout():
    """Station 51 is C51 in the SKA Low layout, but ci5-1 at the ITF"""
    response = configuration_get()

    assert Receptor(id=51, label="ci5-1") in _expanded_receptors(response, "ska_low_itf_ci")


def test_configuration_get_labels_low_stations_by_their_id_when_the_layout_is_unavailable():
    with mock.patch.object(configuration_api, "get_low_station_labels", return_value={}):
        response = configuration_get()

    assert response.ska_low == configuration_from_osd().ska_low
    assert _expanded_receptors(response, "ska_low")[0] == Receptor(id=345, label="345")


def test_configuration_get_labels_mid_receptors_by_their_id():
    response = configuration_get()

    for telescope_id in ("ska_mid", "ska_mid_itf"):
        for subarray in getattr(response, telescope_id).subarrays:
            assert all(
                receptor.label == str(receptor.id) for receptor in subarray.expanded_receptors
            )
    assert _expanded_receptors(response, "ska_mid")[0] == Receptor(id="SKA001", label="SKA001")


def test_configuration_get_succeeds_when_itf_tmdata_is_unavailable():
    """
    The ITF telescopes are supplementary, so a failure to retrieve them
    should not affect the rest of the configuration.
    """
    itfmapper.low_itf_tmdata.cache_clear()
    with mock.patch.object(itfmapper, "TMData", side_effect=RuntimeError("unreachable")):
        response = configuration_get()
    itfmapper.low_itf_tmdata.cache_clear()

    assert list(_telescopes(response)) == ["ska_mid", "ska_mid_itf", "ska_low"]
    assert response.ska_low_itf_ci is None
    assert response.ska_low_itf_em is None
    assert response.issues == []


def test_configuration_get_reports_stations_not_in_osd_receptors():
    """
    The test ITF stations (31, 32, 41, 42, 51, 52) are not in the OSD Low_ITF
    receptors, so each ITF telescope should be reported as a warning.
    """
    response = configuration_get()

    assert response.issues == [
        ValidationIssue(
            message="The allowed stations [51, 52] of the 'SKA-Low-ITF-CI' telescope are not "
            "in the OSD receptors of the 'Low_ITF' subarray. They have been added to its "
            "expanded_receptors, but may fail validation against it.",
            field="$.ska_low_itf_ci.subarrays[0].expanded_receptors",
            level=ValidationIssueType.WARNING,
        ),
        ValidationIssue(
            message="The allowed stations [31, 32, 41, 42] of the 'SKA-Low-ITF-EM' telescope are "
            "not in the OSD receptors of the 'Low_ITF' subarray. They have been added to its "
            "expanded_receptors, but may fail validation against it.",
            field="$.ska_low_itf_em.subarrays[0].expanded_receptors",
            level=ValidationIssueType.WARNING,
        ),
    ]


def test_configuration_get_does_not_duplicate_stations():
    detail = _detail_with_stations([1, 1, 2])

    with mock.patch.object(configuration_api, "get_itf_subarrays", return_value=([detail], [])):
        response = configuration_get()

    assert _receptors(response, "ska_low_itf_ci") == [1, 2]
    assert [receptor.id for receptor in _expanded_receptors(response, "ska_low_itf_ci")] == [1, 2]


def test_configuration_get_has_no_issues_when_stations_are_in_osd_receptors():
    detail = _detail_with_stations(_osd_low_itf_receptors())

    with mock.patch.object(configuration_api, "get_itf_subarrays", return_value=([detail], [])):
        response = configuration_get()

    assert response.issues == []


def test_configuration_get_does_not_modify_cached_osd_configuration():
    configuration_get()

    assert list(_telescopes(configuration_from_osd())) == ["ska_mid", "ska_mid_itf", "ska_low"]
    assert configuration_from_osd().issues == []


def test_configuration_get_omits_an_itf_without_a_telescope_and_reports_it():
    detail = _detail_with_stations(_osd_low_itf_receptors(), name="SKA-Low-ITF-NEW")

    with mock.patch.object(configuration_api, "get_itf_subarrays", return_value=([detail], [])):
        response = configuration_get()

    assert list(_telescopes(response)) == ["ska_mid", "ska_mid_itf", "ska_low"]
    assert response.issues == [
        ValidationIssue(
            message="The 'SKA-Low-ITF-NEW' telescope in the SKA Low ITF TMData is not one of the "
            "ODT configuration telescopes ['ska_low_itf_ci', 'ska_low_itf_em'], so it has "
            "been omitted.",
            level=ValidationIssueType.WARNING,
        )
    ]


def _detail_with_stations(station_ids, name="SKA-Low-ITF-CI"):
    return SubarrayDetail(
        name=name,
        allowed_stations=[Station(id=station_id, label="s") for station_id in station_ids],
    )


def _osd_low_itf_receptors():
    (subarray,), _ = itf_osd_subarrays(Telescope.SKA_LOW, "ska_low_itf_ci")
    return subarray.receptors


def _telescopes(configuration):
    """The telescopes the configuration has, by id"""
    return {
        telescope_id: telescope
        for telescope_id, telescope in configuration
        if telescope_id != "issues" and telescope is not None
    }


def _receptors(configuration, telescope_id):
    return getattr(configuration, telescope_id).subarrays[0].receptors


def _expanded_receptors(configuration, telescope_id):
    return getattr(configuration, telescope_id).subarrays[0].expanded_receptors


def test_configuration_get_reports_an_itf_environment_that_could_not_be_read():
    issue = ValidationIssue(
        message="The 'em' environment in the SKA Low ITF TMData could not be read",
        level=ValidationIssueType.WARNING,
    )

    with mock.patch.object(configuration_api, "get_itf_subarrays", return_value=([], [issue])):
        response = configuration_get()

    assert response.ska_low_itf_em is None
    assert response.issues == [issue]
