from __future__ import annotations

# https://stackoverflow.com/a/50099819
# pylint: disable=no-member,no-name-in-module
import logging
from collections.abc import Callable, Sequence
from enum import StrEnum
from functools import cache
from typing import NamedTuple

import astropy.units as u
import numpy as np
import requests
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astroquery.exceptions import RemoteServiceError, TableParseError
from astroquery.ipac.ned import Ned
from astroquery.simbad import SimbadClass
from pyvo.dal.exceptions import DALAccessError
from requests.adapters import HTTPAdapter
from ska_oso_pdm import (
    GalacticCoordinates,
    ICRSCoordinates,
    RadialVelocity,
    RadialVelocityUnits,
    Target,
)

from ska_oso_services.common.error_handling import CatalogLookupError, NotFoundError
from ska_oso_services.settings import get_settings

LOGGER = logging.getLogger(__name__)

# Seconds to wait for any single catalogue request. Without this an unresponsive
# server (e.g. during a CDS outage) can block a lookup for several minutes.
CATALOGUE_TIMEOUT_S = 3

# NED reports an unknown object as an error rather than as an empty result
NED_NOT_FOUND_MESSAGE = "not currently recognized by the NED name interpreter"

Ned.TIMEOUT = CATALOGUE_TIMEOUT_S


class ReferenceFrame(StrEnum):
    equatorial = "equatorial"
    galactic = "galactic"


class Catalogue(StrEnum):
    simbad = "simbad"
    ned = "ned"


# The catalogues to query, in order, when the caller doesn't specify them
DEFAULT_CATALOGUES = (Catalogue.simbad, Catalogue.ned)


class PositionPrecision(NamedTuple):
    """
    The number of decimal places a position is given to: in the seconds of its right
    ascension and declination, and in its galactic coordinates in degrees.
    """

    ra_seconds: int
    dec_arcseconds: int
    galactic_degrees: int


# The most decimal places a position is given to, and the precision used when a
# catalogue doesn't give one: 0.0001s of right ascension and 0.001" of declination
# are both about 1 mas
MAX_POSITION_PRECISION = PositionPrecision(ra_seconds=4, dec_arcseconds=3, galactic_degrees=7)

# NED gives positions to 5 decimal places of a degree, which is 0.0024s of right
# ascension and 0.036" of declination
NED_POSITION_PRECISION = PositionPrecision(ra_seconds=3, dec_arcseconds=2, galactic_degrees=5)


class CatalogueResult(NamedTuple):
    coordinate: SkyCoord
    radial_velocity: RadialVelocity
    position_precision: PositionPrecision


class CatalogueUnavailableError(Exception):
    """Raised when a catalogue cannot be queried, e.g. it is down or timed out."""


CatalogueLookup = Callable[[str], CatalogueResult | None]


def _as_python_scalar(value):
    """Convert table/array-like values to plain Python scalars where possible."""
    if isinstance(value, (str, int, float)):
        return value

    # Numpy / masked scalar
    if hasattr(value, "item"):
        try:
            return value.item()
        except ValueError, TypeError:
            pass

    # 1-element containers/columns
    if hasattr(value, "__len__") and not isinstance(value, (str, bytes)):
        try:
            if len(value) == 1:
                first = value[0]
                return first.item() if hasattr(first, "item") else first
        except TypeError, IndexError, KeyError:
            pass

    return value


def get_coordinates(
    object_name: str,
    reference_frame: ReferenceFrame,
    catalogues: Sequence[Catalogue] = DEFAULT_CATALOGUES,
) -> Target:
    """
    Query celestial coordinates for a given object name. Each catalogue is
    queried in turn (by default SIMBAD then NED) and the first match is returned.
    A catalogue that is unavailable is skipped.

    Coordinates are given to the precision the catalogue gives the position to, up to
    MAX_POSITION_PRECISION.

    Velocities are handled in the following way:
    Simbad - for each object, a master value is stored which will be either
    a velocity, a redshift or a cz. The function finds out which one this is and
    stores it, with a cz stored as its redshift. The other is set to zero. The value
    is rounded to the precision (number of decimal places) SIMBAD gives for it.
    NED - only the redshift is stored as the velocity has limited precision.
    Velocity is set to zero.

    :param object_name: The name of the object to be queried
    :param reference_frame: Reference frame of the object coordinates to be
        returned
    :param catalogues: The catalogues to query, in order of preference
    :raises NotFoundError: if the object is not in any of the catalogues
    :raises CatalogLookupError: if the object was not found and at least one
        of the catalogues could not be queried
    """
    unavailable = []
    for catalogue in catalogues:
        try:
            result = get_catalogue_lookup(catalogue)(object_name)
        except CatalogueUnavailableError as err:
            LOGGER.warning("Skipping %s as it is unavailable: %s", catalogue.upper(), err)
            unavailable.append(catalogue)
            continue

        if result is not None:
            if reference_frame == ReferenceFrame.galactic:
                reference_coordinate = _sky_coord_to_pdm_gal(
                    result.coordinate, result.position_precision
                )
            else:
                reference_coordinate = _sky_coord_to_pdm_icrs(
                    result.coordinate, result.position_precision
                )

            return Target(
                name=object_name,
                reference_coordinate=reference_coordinate,
                radial_velocity=result.radial_velocity,
            )

    if unavailable:
        raise CatalogLookupError(
            f"Unable to look up {object_name} as {_join_names(unavailable)} could not be "
            "reached. Please try again later or manually input target details."
        )

    raise NotFoundError(
        f"Object {object_name} not found in {_join_names(catalogues)}. "
        "Please try again or manually input target details."
    )


def get_catalogue_lookup(catalogue: Catalogue) -> CatalogueLookup:
    """
    Return the function that looks up an object in the given catalogue.

    Each lookup function returns a CatalogueResult if the object is found, None if
    it is not, and raises CatalogueUnavailableError if the catalogue can't be queried.
    """
    match catalogue:
        case Catalogue.simbad:
            return lookup_in_simbad
        case Catalogue.ned:
            return lookup_in_ned
    raise ValueError(f"No lookup available for catalogue {catalogue}")


def lookup_in_simbad(object_name: str) -> CatalogueResult | None:
    # The servers set by SIMBAD_SERVERS, tried in order until one can be queried
    servers = get_settings().simbad_servers
    for server in servers:
        LOGGER.debug("Looking up %s in SIMBAD at %s", object_name, server)
        try:
            result_table_simbad = _simbad_client(server).query_object(object_name)
            break
        except (DALAccessError, requests.RequestException) as err:
            LOGGER.warning("SIMBAD server %s could not be queried: %s", server, err)
    else:
        raise CatalogueUnavailableError(f"No SIMBAD server could be reached: {servers}")

    if len(result_table_simbad) == 0:
        return None

    coordinate = SkyCoord(
        result_table_simbad["ra"][0],
        result_table_simbad["dec"][0],
        unit=(u.degree, u.degree),
        frame="icrs",
    )

    # Determine if stored information is redshift or velocity. A cz value ("c") is
    # also stored as its redshift, whereas its rvz_radvel is a derived relativistic velocity
    rvz_type = _as_python_scalar(result_table_simbad["rvz_type"])
    match rvz_type:
        case "z" | "c":
            radial_velocity = RadialVelocity(
                redshift=_round_to_simbad_precision(
                    result_table_simbad, "rvz_redshift", "rvz_redshift_prec"
                )
            )
        case "v":
            radial_velocity = RadialVelocity(
                quantity=(
                    u.Quantity(
                        value=_round_to_simbad_precision(
                            result_table_simbad, "rvz_radvel", "rvz_radvel_prec"
                        ),
                        unit=RadialVelocityUnits.KM_PER_SEC,
                    )
                )
            )
        case _:
            # The other rvz_type that might be stored in simbad are not supported
            radial_velocity = RadialVelocity()

    return CatalogueResult(
        coordinate=coordinate,
        radial_velocity=radial_velocity,
        position_precision=_simbad_position_precision(result_table_simbad),
    )


def _simbad_position_precision(result_table: Table) -> PositionPrecision:
    """
    Return the precision of a SIMBAD position, from the precision codes SIMBAD gives
    its right ascension and declination. A code of 5 is 1", 6 is 0.1", 7 is 0.01" and
    so on, with lower codes coarser than 1". As SIMBAD itself displays a position, the
    declination's arcseconds are given to (code - 5) decimal places, the right
    ascension's seconds to one more as they are 15 times larger, and galactic
    coordinates to (code - 1) decimal places of a degree.

    The precision is limited to between whole seconds and MAX_POSITION_PRECISION, and
    is MAX_POSITION_PRECISION if SIMBAD has no precision for the position.
    """
    ra_code = _simbad_int_or_none(result_table, "ra_prec")
    dec_code = _simbad_int_or_none(result_table, "dec_prec")
    if ra_code is None or dec_code is None:
        return MAX_POSITION_PRECISION

    return PositionPrecision(
        ra_seconds=_limit_decimal_places(ra_code - 4, MAX_POSITION_PRECISION.ra_seconds),
        dec_arcseconds=_limit_decimal_places(dec_code - 5, MAX_POSITION_PRECISION.dec_arcseconds),
        # Galactic coordinates combine both, so take the coarser of the two
        galactic_degrees=_limit_decimal_places(
            min(ra_code, dec_code) - 1, MAX_POSITION_PRECISION.galactic_degrees
        ),
    )


def _limit_decimal_places(decimal_places: int, most: int) -> int:
    return min(max(decimal_places, 0), most)


def _round_to_simbad_precision(
    result_table: Table, value_column: str, precision_column: str
) -> float:
    """
    Round a SIMBAD velocity or redshift to the number of decimal places SIMBAD gives
    as its precision. A value SIMBAD derives from another, such as the redshift of a
    cz measurement, otherwise carries many more decimal places than were measured.
    The value is returned as it is if SIMBAD has no precision for it.
    """
    value = float(_as_python_scalar(result_table[value_column]))
    precision = _simbad_int_or_none(result_table, precision_column)
    if precision is None:
        return value
    return round(value, precision)


def _simbad_int_or_none(result_table: Table, column: str) -> int | None:
    """Return a SIMBAD integer value, or None if SIMBAD doesn't have one."""
    # Read the row directly: for a masked (missing) value _as_python_scalar would
    # return the column's underlying fill value rather than recognising it as missing
    value = result_table[column][0]
    if np.ma.is_masked(value):
        return None
    return int(value)


def lookup_in_ned(object_name: str) -> CatalogueResult | None:
    LOGGER.debug("Looking up %s in NED", object_name)
    try:
        result_table_ned = Ned.query_object(object_name)
    except RemoteServiceError as err:
        if NED_NOT_FOUND_MESSAGE in str(err):
            return None
        raise CatalogueUnavailableError(f"NED returned an error: {err}") from err
    except (TableParseError, requests.RequestException) as err:
        raise CatalogueUnavailableError(f"NED could not be queried: {err}") from err

    if len(result_table_ned) == 0:
        return None

    coordinate = SkyCoord(
        result_table_ned["RA"][0],
        result_table_ned["DEC"][0],
        unit=(u.degree, u.degree),
        frame="icrs",
    )

    # For NED we only take the redshift
    if hasattr(result_table_ned["Redshift"], "mask") and result_table_ned["Redshift"].mask[0]:
        radial_velocity = RadialVelocity(redshift=0)
    else:
        radial_velocity = RadialVelocity(
            redshift=float(_as_python_scalar(result_table_ned["Redshift"][0]))
        )

    return CatalogueResult(
        coordinate=coordinate,
        radial_velocity=radial_velocity,
        position_precision=NED_POSITION_PRECISION,
    )


class _TimeoutHTTPAdapter(HTTPAdapter):
    """Applies CATALOGUE_TIMEOUT_S to any request sent without its own timeout."""

    def send(self, request, **kwargs):
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = CATALOGUE_TIMEOUT_S
        return super().send(request, **kwargs)


@cache
def _simbad_client(server: str) -> SimbadClass:
    """
    Return a SIMBAD client for the given server that also returns velocities and the
    precision of positions.
    Clients are reused so the requests made while setting one up only happen once
    per server, leaving a single request per lookup.
    """
    simbad = SimbadClass()
    # astroquery's server setter only accepts the CDS and Harvard servers, so the
    # server its TAP URL is built from is set directly to allow other mirrors, e.g. IDIA's
    simbad._server = server
    # astroquery doesn't set an HTTP timeout on SIMBAD's TAP requests, and setting
    # SimbadClass.timeout makes a request to the server, so add one to its session.
    simbad._session.mount("https://", _TimeoutHTTPAdapter())
    simbad.add_votable_fields("velocity", "ra_prec", "dec_prec")
    return simbad


def _join_names(catalogues: Sequence[Catalogue]) -> str:
    return " or ".join(catalogue.upper() for catalogue in catalogues)


def _sky_coord_to_pdm_icrs(sky_coord: SkyCoord, precision: PositionPrecision) -> ICRSCoordinates:
    return ICRSCoordinates(
        ra_str=sky_coord.icrs.ra.to_string(
            u.hourangle, sep=":", pad=True, precision=precision.ra_seconds
        ),
        dec_str=sky_coord.icrs.dec.to_string(
            u.degree, sep=":", pad=True, precision=precision.dec_arcseconds
        ),
    )


def _sky_coord_to_pdm_gal(
    sky_coord: SkyCoord, precision: PositionPrecision
) -> GalacticCoordinates:
    return GalacticCoordinates(
        l=round(float(sky_coord.galactic.l.deg), precision.galactic_degrees),
        b=round(float(sky_coord.galactic.b.deg), precision.galactic_degrees),
    )
