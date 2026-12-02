from unittest import mock
from urllib.parse import urlsplit

import pytest
import requests
from astropy.table import MaskedColumn, Table
from astropy.units import Quantity
from astroquery.exceptions import RemoteServiceError, TableParseError
from astroquery.simbad import SimbadClass
from pyvo.dal.exceptions import DALAccessError, DALServiceError
from ska_oso_pdm import GalacticCoordinates, ICRSCoordinates, RadialVelocity, Target

import ska_oso_services.settings as settings_module
from ska_oso_services.common.coordinateslookup import (
    CATALOGUE_TIMEOUT_S,
    Catalogue,
    CatalogueUnavailableError,
    ReferenceFrame,
    _simbad_client,
    _TimeoutHTTPAdapter,
    get_catalogue_lookup,
    get_coordinates,
    lookup_in_ned,
    lookup_in_simbad,
)
from ska_oso_services.common.error_handling import CatalogLookupError, NotFoundError
from ska_oso_services.settings import DEFAULT_SIMBAD_SERVERS, Settings, get_settings

MODULE = "ska_oso_services.common.coordinateslookup"

SIMBAD_RESULT_WITH_VELOCITY = Table(
    {
        "ra": [204.25383],
        "dec": [-29.865761111111112],
        # M83's position is given to 0.1 mas
        "ra_prec": [9],
        "dec_prec": [9],
        "rvz_type": ["v"],
        "rvz_radvel": [519.1],
        "rvz_radvel_prec": [1],
        # SIMBAD derives the redshift from the velocity, and gives it no precision
        "rvz_redshift": [0.0017330329174689574],
        "rvz_redshift_prec": MaskedColumn([0], mask=[True]),
    }
)
SIMBAD_RESULT_WITH_REDSHIFT = Table(
    {
        "ra": [204.25383],
        "dec": [-29.865761111111112],
        "ra_prec": [9],
        "dec_prec": [9],
        "rvz_type": ["z"],
        "rvz_radvel": [519.1],
        "rvz_radvel_prec": [0],
        "rvz_redshift": [0.0017330329174689574],
        "rvz_redshift_prec": [5],
    }
)
EMPTY_SIMBAD_RESULT = Table(
    names=(
        "ra",
        "dec",
        "ra_prec",
        "dec_prec",
        "rvz_type",
        "rvz_radvel",
        "rvz_radvel_prec",
        "rvz_redshift",
        "rvz_redshift_prec",
    )
)

NED_RESULT = Table({"RA": [204.25396], "DEC": [-29.86542], "Redshift": [0.001711]})
NED_RESULT_WITHOUT_REDSHIFT = Table(
    {"RA": [204.25396], "DEC": [-29.86542], "Redshift": MaskedColumn([0.0], mask=[True])}
)
NED_NOT_FOUND_ERROR = RemoteServiceError(
    "The remote service returned the following error message.\nERROR: The object name that "
    "you have submitted is not currently recognized by the NED name interpreter."
)

SIMBAD_ICRS_COORDINATES = ICRSCoordinates(ra_str="13:37:00.9192", dec_str="-29:51:56.740")
# NED gives positions to 5 decimal places of a degree, so to 0.001s and 0.01"
NED_ICRS_COORDINATES = ICRSCoordinates(ra_str="13:37:00.950", dec_str="-29:51:55.51")

TEST_TARGET_WITH_VELOCITY = Target(
    name="M83",
    reference_coordinate=SIMBAD_ICRS_COORDINATES,
    radial_velocity=RadialVelocity(quantity=Quantity(value=519.1, unit="km/s")),
)
TEST_NED_TARGET_WITH_REDSHIFT = Target(
    name="M83",
    reference_coordinate=NED_ICRS_COORDINATES,
    radial_velocity=RadialVelocity(redshift=0.001711),
)


def use_simbad_servers(servers: tuple[str, ...]):
    """Patches the settings to look up coordinates in these SIMBAD servers, in order."""
    return mock.patch.object(
        settings_module,
        "SETTINGS",
        get_settings().model_copy(update={"simbad_servers": servers}),
    )


@pytest.fixture(name="simbad_clients")
def fixture_simbad_clients():
    """
    Mock SIMBAD clients for the CDS server and then the Harvard and IDIA mirrors,
    the default order they are tried in
    """
    clients = tuple(mock.MagicMock() for _ in DEFAULT_SIMBAD_SERVERS)
    clients_by_server = dict(zip(DEFAULT_SIMBAD_SERVERS, clients))
    with (
        use_simbad_servers(DEFAULT_SIMBAD_SERVERS),
        mock.patch(f"{MODULE}._simbad_client", side_effect=clients_by_server.__getitem__),
    ):
        yield clients


@pytest.fixture(name="ned")
def fixture_ned():
    with mock.patch(f"{MODULE}.Ned") as ned:
        yield ned


@pytest.fixture(name="sent_requests")
def fixture_sent_requests():
    """
    Fail every HTTP request as though it timed out, recording the URL and timeout
    each was sent with, so the real SIMBAD client can be used offline.
    """
    sent = []

    def send(request, timeout=None, **_):
        sent.append((request.url, timeout))
        raise requests.ConnectTimeout(f"Connection to {request.url} timed out")

    with mock.patch("requests.adapters.HTTPAdapter.send", side_effect=send):
        yield sent


def test_found_in_simbad(simbad_clients, ned):
    cds, *mirrors = simbad_clients
    cds.query_object.return_value = SIMBAD_RESULT_WITH_VELOCITY

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    assert result == TEST_TARGET_WITH_VELOCITY
    # One request in total: the position and velocity come from the same query
    cds.query_object.assert_called_once()
    for mirror in mirrors:
        mirror.query_object.assert_not_called()
    ned.query_object.assert_not_called()


@pytest.mark.parametrize("rvz_type", ["z", "c"])
def test_found_in_simbad_with_redshift(simbad_clients, ned, rvz_type):
    # SIMBAD stores a cz measurement ("c") as its redshift too
    cds, *_ = simbad_clients
    simbad_result = SIMBAD_RESULT_WITH_REDSHIFT.copy()
    simbad_result["rvz_type"] = [rvz_type]
    cds.query_object.return_value = simbad_result

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    # Rounded to the 5 decimal places SIMBAD gives as the redshift's precision
    assert result.radial_velocity == RadialVelocity(redshift=0.00173)


def test_simbad_velocity_is_rounded_to_its_precision(simbad_clients, ned):
    cds, *_ = simbad_clients
    simbad_result = SIMBAD_RESULT_WITH_VELOCITY.copy()
    simbad_result["rvz_radvel"] = [519.0987]
    cds.query_object.return_value = simbad_result

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    # Rounded rather than truncated, which would give 519.0
    assert result.radial_velocity == RadialVelocity(quantity=Quantity(value=519.1, unit="km/s"))


@pytest.mark.parametrize(
    "rvz_type, precision_column, expected",
    [
        ("v", "rvz_radvel_prec", RadialVelocity(quantity=Quantity(value=519.1, unit="km/s"))),
        ("z", "rvz_redshift_prec", RadialVelocity(redshift=0.0017330329174689574)),
    ],
)
def test_simbad_value_without_precision_is_not_rounded(
    simbad_clients, ned, rvz_type, precision_column, expected
):
    cds, *_ = simbad_clients
    simbad_result = SIMBAD_RESULT_WITH_REDSHIFT.copy()
    simbad_result["rvz_type"] = [rvz_type]
    # A masked precision has an underlying value, which must not be used to round
    simbad_result[precision_column] = MaskedColumn([0], mask=[True])
    cds.query_object.return_value = simbad_result

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    assert result.radial_velocity == expected


def test_found_in_simbad_galactic(simbad_clients, ned):
    cds, *_ = simbad_clients
    cds.query_object.return_value = SIMBAD_RESULT_WITH_VELOCITY

    result = get_coordinates("M83", ReferenceFrame.galactic)

    assert result.reference_coordinate == GalacticCoordinates(l=314.5835776, b=31.9726999)


@pytest.mark.parametrize(
    "ra_prec, dec_prec, expected_icrs, expected_galactic",
    [
        # 0.01"
        (
            7,
            7,
            ICRSCoordinates(ra_str="13:37:00.919", dec_str="-29:51:56.74"),
            GalacticCoordinates(l=314.583578, b=31.9727),
        ),
        # 1", as for many X-ray positions
        (
            5,
            5,
            ICRSCoordinates(ra_str="13:37:00.9", dec_str="-29:51:57"),
            GalacticCoordinates(l=314.5836, b=31.9727),
        ),
        # 1', which whole seconds are the coarsest coordinates given to
        (
            3,
            3,
            ICRSCoordinates(ra_str="13:37:01", dec_str="-29:51:57"),
            GalacticCoordinates(l=314.58, b=31.97),
        ),
        # Galactic coordinates combine both, so are given to the coarser of the two
        (
            9,
            5,
            ICRSCoordinates(ra_str="13:37:00.9192", dec_str="-29:51:57"),
            GalacticCoordinates(l=314.5836, b=31.9727),
        ),
    ],
)
def test_simbad_position_is_given_to_its_precision(
    simbad_clients, ned, ra_prec, dec_prec, expected_icrs, expected_galactic
):
    cds, *_ = simbad_clients
    simbad_result = SIMBAD_RESULT_WITH_VELOCITY.copy()
    simbad_result["ra_prec"] = [ra_prec]
    simbad_result["dec_prec"] = [dec_prec]
    cds.query_object.return_value = simbad_result

    icrs = get_coordinates("M83", ReferenceFrame.equatorial).reference_coordinate
    galactic = get_coordinates("M83", ReferenceFrame.galactic).reference_coordinate

    assert icrs == expected_icrs
    assert galactic == expected_galactic


def test_simbad_position_without_precision_is_given_to_the_most_precision(simbad_clients, ned):
    cds, *_ = simbad_clients
    simbad_result = SIMBAD_RESULT_WITH_VELOCITY.copy()
    # A masked precision has an underlying value, which must not be used
    simbad_result["ra_prec"] = MaskedColumn([0], mask=[True])
    simbad_result["dec_prec"] = MaskedColumn([0], mask=[True])
    cds.query_object.return_value = simbad_result

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    assert result.reference_coordinate == SIMBAD_ICRS_COORDINATES


def test_found_in_ned_galactic(simbad_clients, ned):
    cds, *_ = simbad_clients
    cds.query_object.return_value = EMPTY_SIMBAD_RESULT
    ned.query_object.return_value = NED_RESULT

    result = get_coordinates("M83", ReferenceFrame.galactic)

    # To the 5 decimal places of a degree NED gives positions to
    assert result.reference_coordinate == GalacticCoordinates(l=314.58379, b=31.97301)


def test_not_found_in_simbad_found_in_ned(simbad_clients, ned):
    cds, *mirrors = simbad_clients
    cds.query_object.return_value = EMPTY_SIMBAD_RESULT
    ned.query_object.return_value = NED_RESULT

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    assert result == TEST_NED_TARGET_WITH_REDSHIFT
    # The mirrors are only for when CDS can't be reached, not for objects it doesn't have
    for mirror in mirrors:
        mirror.query_object.assert_not_called()


def test_found_in_ned_without_redshift(simbad_clients, ned):
    cds, *_ = simbad_clients
    cds.query_object.return_value = EMPTY_SIMBAD_RESULT
    ned.query_object.return_value = NED_RESULT_WITHOUT_REDSHIFT

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    assert result.radial_velocity == RadialVelocity(redshift=0)


def test_not_found_in_simbad_or_ned(simbad_clients, ned):
    cds, *_ = simbad_clients
    cds.query_object.return_value = EMPTY_SIMBAD_RESULT
    ned.query_object.side_effect = NED_NOT_FOUND_ERROR

    with pytest.raises(NotFoundError) as err:
        get_coordinates("dummy name", ReferenceFrame.equatorial)

    assert (
        err.value.detail == "Object dummy name not found in SIMBAD or NED. "
        "Please try again or manually input target details."
    )


@pytest.mark.parametrize(
    "error",
    [
        DALServiceError("Connection failed"),
        requests.ConnectTimeout("Connection to simbad.cds.unistra.fr timed out"),
    ],
)
def test_simbad_cds_unavailable_uses_harvard_mirror(simbad_clients, ned, error):
    cds, harvard, idia = simbad_clients
    cds.query_object.side_effect = error
    harvard.query_object.return_value = SIMBAD_RESULT_WITH_VELOCITY

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    assert result == TEST_TARGET_WITH_VELOCITY
    idia.query_object.assert_not_called()
    ned.query_object.assert_not_called()


def test_simbad_cds_and_harvard_unavailable_uses_idia_mirror(simbad_clients, ned):
    cds, harvard, idia = simbad_clients
    cds.query_object.side_effect = DALServiceError("Connection failed")
    harvard.query_object.side_effect = requests.ReadTimeout("Read timed out.")
    idia.query_object.return_value = SIMBAD_RESULT_WITH_VELOCITY

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    assert result == TEST_TARGET_WITH_VELOCITY
    ned.query_object.assert_not_called()


def test_simbad_servers_are_tried_in_the_configured_order(simbad_clients, ned):
    cds, harvard, idia = simbad_clients
    idia.query_object.return_value = SIMBAD_RESULT_WITH_VELOCITY

    with use_simbad_servers(("simbad.idia.ac.za", "simbad.cds.unistra.fr")):
        result = get_coordinates("M83", ReferenceFrame.equatorial)

    assert result == TEST_TARGET_WITH_VELOCITY
    cds.query_object.assert_not_called()
    harvard.query_object.assert_not_called()


def test_simbad_servers_are_read_from_the_environment(monkeypatch):
    # As the Helm chart sets it, from a list joined with commas
    monkeypatch.setenv("SIMBAD_SERVERS", "simbad.idia.ac.za, simbad.cds.unistra.fr")

    assert Settings().simbad_servers == ("simbad.idia.ac.za", "simbad.cds.unistra.fr")


def test_simbad_unavailable_found_in_ned(simbad_clients, ned):
    for client in simbad_clients:
        client.query_object.side_effect = DALServiceError("Connection failed")
    ned.query_object.return_value = NED_RESULT

    result = get_coordinates("M83", ReferenceFrame.equatorial)

    assert result == TEST_NED_TARGET_WITH_REDSHIFT


def test_simbad_unavailable_not_found_in_ned(simbad_clients, ned):
    for client in simbad_clients:
        client.query_object.side_effect = DALServiceError("Connection failed")
    ned.query_object.side_effect = NED_NOT_FOUND_ERROR

    # The object may be in SIMBAD, so this isn't reported as not found
    with pytest.raises(CatalogLookupError) as err:
        get_coordinates("dummy name", ReferenceFrame.equatorial)

    assert (
        err.value.detail == "Unable to look up dummy name as SIMBAD could not be reached. "
        "Please try again later or manually input target details."
    )


@pytest.mark.parametrize(
    "error",
    [
        RemoteServiceError("The remote service returned an error, but with no message."),
        TableParseError("Failed to parse NED result!"),
        requests.ReadTimeout("Read timed out."),
    ],
)
def test_ned_unavailable_not_found_in_simbad(simbad_clients, ned, error):
    cds, *_ = simbad_clients
    cds.query_object.return_value = EMPTY_SIMBAD_RESULT
    ned.query_object.side_effect = error

    with pytest.raises(CatalogLookupError) as err:
        get_coordinates("dummy name", ReferenceFrame.equatorial)

    assert "as NED could not be reached" in err.value.detail


def test_all_catalogues_unavailable(simbad_clients, ned):
    for client in simbad_clients:
        client.query_object.side_effect = DALServiceError("Connection failed")
    ned.query_object.side_effect = requests.ConnectionError("Connection refused")

    with pytest.raises(CatalogLookupError) as err:
        get_coordinates("dummy name", ReferenceFrame.equatorial)

    assert "as SIMBAD or NED could not be reached" in err.value.detail


def test_only_given_catalogues_are_queried(simbad_clients, ned):
    ned.query_object.return_value = NED_RESULT

    result = get_coordinates("M83", ReferenceFrame.equatorial, catalogues=[Catalogue.ned])

    assert result == TEST_NED_TARGET_WITH_REDSHIFT
    for client in simbad_clients:
        client.query_object.assert_not_called()


@pytest.mark.parametrize(
    "catalogue, expected_lookup",
    [(Catalogue.simbad, lookup_in_simbad), (Catalogue.ned, lookup_in_ned)],
)
def test_get_catalogue_lookup(catalogue, expected_lookup):
    assert get_catalogue_lookup(catalogue) is expected_lookup


def test_simbad_client_setup_requests_time_out(sent_requests):
    # Use the real clients, whose setup makes requests before the lookup is sent
    _simbad_client.cache_clear()

    with pytest.raises(CatalogueUnavailableError):
        lookup_in_simbad("M83")

    assert {urlsplit(url).hostname for url, _ in sent_requests} == set(
        get_settings().simbad_servers
    )
    assert all(timeout == CATALOGUE_TIMEOUT_S for _, timeout in sent_requests)


# Skip the requests made while setting up the client so only the lookup's query is sent
@mock.patch.object(SimbadClass, "hardlimit", 10000)
@mock.patch.object(SimbadClass, "add_votable_fields")
@pytest.mark.parametrize("server", DEFAULT_SIMBAD_SERVERS)
def test_simbad_query_times_out(mock_add_votable_fields, server, sent_requests):
    # Call the uncached function so the client isn't kept for other tests
    client = _simbad_client.__wrapped__(server)

    with pytest.raises((DALAccessError, requests.RequestException)):
        client.query_object("M83")

    mock_add_votable_fields.assert_called_once_with("velocity", "ra_prec", "dec_prec")
    # Each client queries its own server, including mirrors astroquery doesn't list
    assert sent_requests == [(f"https://{server}/simbad/sim-tap/sync", CATALOGUE_TIMEOUT_S)]


def test_timeout_adapter_only_sets_missing_timeout():
    with mock.patch("requests.adapters.HTTPAdapter.send") as mock_send:
        _TimeoutHTTPAdapter().send(mock.sentinel.request, timeout=None)
        _TimeoutHTTPAdapter().send(mock.sentinel.request, timeout=60)

    assert mock_send.call_args_list == [
        mock.call(mock.sentinel.request, timeout=CATALOGUE_TIMEOUT_S),
        mock.call(mock.sentinel.request, timeout=60),
    ]
