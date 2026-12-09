"""
Component level tests for the /oda/configuration paths of ska-oso-services API.

These will run from a test pod inside a kubernetes cluster, making requests
to a deployment of ska-oso-services in the same cluster
"""

from http import HTTPStatus

import pytest

from . import OSO_SERVICES_URL


@pytest.mark.parametrize(
    "identifier, reference_frame, expected_response",
    [
        (
            "47 Tuc",
            "equatorial",
            {
                "name": "47 Tuc",
                "pointing_pattern": {
                    "active": "SinglePointParameters",
                    "parameters": [
                        {
                            "kind": "SinglePointParameters",
                            "offset_x_arcsec": 0.0,
                            "offset_y_arcsec": 0.0,
                        }
                    ],
                },
                "reference_coordinate": {
                    "kind": "icrs",
                    # To the 0.01" precision SIMBAD gives 47 Tuc's position
                    "ra_str": "00:24:05.359",
                    "dec_str": "-72:04:53.20",
                    "pm_ra": 0.0,
                    "pm_dec": 0.0,
                    "parallax": 0.0,
                    "epoch": 2000.0,
                },
                "radial_velocity": {
                    "quantity": {"value": -17.2, "unit": "km / s"},
                    "definition": "RADIO",
                    "reference_frame": "LSRK",
                    "redshift": 0.0,
                },
            },
        ),
        (
            "47 Tuc",
            "galactic",
            {
                "name": "47 Tuc",
                "pointing_pattern": {
                    "active": "SinglePointParameters",
                    "parameters": [
                        {
                            "kind": "SinglePointParameters",
                            "offset_x_arcsec": 0.0,
                            "offset_y_arcsec": 0.0,
                        }
                    ],
                },
                "reference_coordinate": {
                    "kind": "galactic",
                    "l": 305.895333,
                    "b": -44.889114,
                    "pm_l": 0.0,
                    "pm_b": 0.0,
                    "epoch": 2000.0,
                    "parallax": 0.0,
                },
                "radial_velocity": {
                    "quantity": {"value": -17.2, "unit": "km / s"},
                    "definition": "RADIO",
                    "reference_frame": "LSRK",
                    "redshift": 0.0,
                },
            },
        ),
        (
            "M31",
            "equatorial",
            {
                "name": "M31",
                "pointing_pattern": {
                    "active": "SinglePointParameters",
                    "parameters": [
                        {
                            "kind": "SinglePointParameters",
                            "offset_x_arcsec": 0.0,
                            "offset_y_arcsec": 0.0,
                        }
                    ],
                },
                "reference_coordinate": {
                    "kind": "icrs",
                    # To the 0.01" precision SIMBAD gives M31's position
                    "ra_str": "00:42:44.330",
                    "dec_str": "41:16:07.50",
                    "pm_ra": 0.0,
                    "pm_dec": 0.0,
                    "parallax": 0.0,
                    "epoch": 2000.0,
                },
                "radial_velocity": {
                    "quantity": {
                        "value": -300.0,
                        "unit": "km / s",
                    },
                    "definition": "RADIO",
                    "reference_frame": "LSRK",
                    "redshift": 0.0,
                },
            },
        ),
        (
            "N10",
            "galactic",
            {
                "name": "N10",
                "pointing_pattern": {
                    "active": "SinglePointParameters",
                    "parameters": [
                        {
                            "kind": "SinglePointParameters",
                            "offset_x_arcsec": 0.0,
                            "offset_y_arcsec": 0.0,
                        }
                    ],
                },
                "reference_coordinate": {
                    "kind": "galactic",
                    "l": 354.2101588,
                    "b": -78.5856477,
                    "pm_l": 0.0,
                    "pm_b": 0.0,
                    "epoch": 2000.0,
                    "parallax": 0.0,
                },
                "radial_velocity": {
                    "quantity": {"value": 6800.0, "unit": "km / s"},
                    "definition": "RADIO",
                    "reference_frame": "LSRK",
                    "redshift": 0.0,
                },
            },
        ),
        (
            "PMN J1924-2914",
            "galactic",
            {
                "name": "PMN J1924-2914",
                "pointing_pattern": {
                    "active": "SinglePointParameters",
                    "parameters": [
                        {
                            "kind": "SinglePointParameters",
                            "offset_x_arcsec": 0.0,
                            "offset_y_arcsec": 0.0,
                        }
                    ],
                },
                "reference_coordinate": {
                    "kind": "galactic",
                    "l": 9.3440789,
                    "b": -19.6067907,
                    "pm_l": 0.0,
                    "pm_b": 0.0,
                    "epoch": 2000.0,
                    "parallax": 0.0,
                },
                "radial_velocity": {
                    "quantity": {"value": 0.0, "unit": "km / s"},
                    "definition": "RADIO",
                    "reference_frame": "LSRK",
                    "redshift": 0.35263,
                },
            },
        ),
    ],
)
def test_coordinates_get(authrequests, identifier, reference_frame, expected_response):
    """
    Test that the GET /coordinates path receives the request
    and returns a success response with the resolved coordinates
    """

    response = authrequests.get(f"{OSO_SERVICES_URL}/coordinates/{identifier}/{reference_frame}")

    assert response.status_code == HTTPStatus.OK, response.json()
    assert response.json()["reference_coordinate"] == expected_response["reference_coordinate"]
