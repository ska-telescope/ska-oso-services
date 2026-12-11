"""
Unit tests for ska_oso_services.api
"""

from http import HTTPStatus
from sys import maxsize
from unittest import mock

import pytest
from pydantic import ValidationError
from ska_db_oda.repository.domain.errors import ODAIntegrityError, ODANotFound
from ska_oso_pdm import ICRSCoordinates, Target
from ska_oso_pdm.project import ObservingBlock

from ska_oso_services.odt.service.target_grouping import Pointing
from tests.conftest import ODT_BASE_API_URL
from tests.unit.util import TestDataFactory, assert_json_is_equal

PRJS_API_URL = f"{ODT_BASE_API_URL}/prjs"


class TestProjectGet:
    def test_prjs_get_existing_prj(self, client_with_uow_mock):
        """
        Check the prjs_get method returns the expected Project and status code
        """
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        uow_mock.prjs.get.return_value = project

        result = client.get(f"{PRJS_API_URL}/prj-1234")

        assert_json_is_equal(result.text, project.model_dump_json())
        assert result.status_code == HTTPStatus.OK

    def test_prjs_get_not_found_prj(self, client_with_uow_mock):
        """
        Check the prjs_get method returns the Not Found error when identifier not in ODA
        """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = ODANotFound(identifier="prj-1234")

        result = client.get(f"{PRJS_API_URL}/prj-1234")
        assert result.json()["detail"] == "The requested identifier prj-1234 could not be found."
        assert result.status_code == HTTPStatus.NOT_FOUND

    def test_prjs_get_error(self, client_with_uow_mock):
        """
        Check the prjs_get method returns a formatted error
        when ODA responds with an error
        """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = ValueError("Something bad!")

        # Middleware re-raises exceptions to make visible to tests and servers:
        # https://github.com/encode/starlette/blob/master/starlette/middleware/errors.py#L186
        with pytest.raises(ValueError):
            response = client.get(f"{PRJS_API_URL}/prj-1234")
            result = response.json()

            assert result["status"] == HTTPStatus.INTERNAL_SERVER_ERROR
            assert result["title"] == "Internal Server Error"
            assert result["detail"] == "ValueError('Something bad!')"
            assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestProjectStatus:
    def test_prjs_status_get_existing_prj(self, client_with_uow_mock):
        """
        Check the prjs_status_get method returns the expected Status and status code
        """
        client, uow_mock = client_with_uow_mock
        status = {"entity_id": "prj-1234", "status": "READY", "updated_by": "TestUser"}
        uow_mock.status.get_current_status.return_value = status

        result = client.get(f"{PRJS_API_URL}/prj-1234/status")

        assert result.status_code == HTTPStatus.OK
        assert result.json()["status"] == status["status"]

    def test_prjs_status_get_not_found_prj(self, client_with_uow_mock):
        """
        Check the prjs_status_get method returns the Not Found error when identifier not in ODA
        """
        client, uow_mock = client_with_uow_mock
        uow_mock.status.get_current_status.side_effect = ODANotFound(identifier="prj-1234")

        result = client.get(f"{PRJS_API_URL}/prj-1234/status")

        assert result.json()["detail"] == "The requested identifier prj-1234 could not be found."
        assert result.status_code == HTTPStatus.NOT_FOUND


class TestProjectPost:
    def test_prjs_post_success(self, client_with_uow_mock):
        """
        Check the prjs_post method returns the expected response
        """
        client, uow_mock = client_with_uow_mock
        created_project = TestDataFactory.project()
        uow_mock.prjs.add.return_value = created_project
        uow_mock.prjs.get.return_value = created_project

        result = client.post(
            f"{PRJS_API_URL}",
            data=TestDataFactory.project(prj_id=None).model_dump_json(),
            headers={"Content-type": "application/json"},
        )

        assert result.status_code == HTTPStatus.OK
        assert_json_is_equal(result.text, created_project.model_dump_json())

    def test_prjs_post_with_minimum_body(self, client_with_uow_mock):
        """
        Check the prjs_post method returns an 'empty' project with a
        single observing block if a request body with only the valid fields is sent
        """
        client, uow_mock = client_with_uow_mock
        created_project = TestDataFactory.project()
        uow_mock.prjs.add.return_value = created_project
        uow_mock.prjs.get.return_value = created_project

        result = client.post(f"{PRJS_API_URL}")

        assert result.status_code == HTTPStatus.OK
        assert_json_is_equal(result.text, created_project.model_dump_json())
        # Check that the persisted value has an empty observing block
        args, _ = uow_mock.prjs.add.call_args
        assert len(args[0].obs_blocks) == 1

    def test_prjs_post_existing_prj_id_raises_error(self, client_with_uow_mock):
        """
        Check the prjs_post method returns a validation error if the user
        gives a prj_id that already exists, as we don't want to just silently overwrite this
        """

        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.__contains__.return_value = True

        result = client.post(
            f"{PRJS_API_URL}",
            data=TestDataFactory.project().model_dump_json(),
            headers={"Content-type": "application/json"},
        )

        assert result.status_code == HTTPStatus.CONFLICT
        assert result.json() == {"detail": "prj_id already present in the ODA."}

    # TODO validate sbd_ids exist?
    # TODO extract to service layer
    # @mock.patch("ska_oso_services.odt.api.prjs.validate_prj")
    # def test_sbds_post_value_error(self, mock_validate, client_with_uow_mock):
    #     """
    #     Check the sbds_post method returns the validation error in a response
    #     """
    #     mock_validate.return_value = {"validation_errors": ["some validation error"]}
    #
    #     result = client.post(
    #         f"{SBDS_API_URL}",
    #         data=SBDEFINITION_WITHOUT_ID_JSON,
    #         headers={"Content-type": "application/json"},
    #     )
    #
    #     assert result.json == {
    #         "status": HTTPStatus.BAD_REQUEST,
    #         "title": "Validation Failed",
    #         "detail": "SBD validation failed: 'some validation error'",
    #     }
    #     assert result.status_code == HTTPStatus.BAD_REQUEST

    def test_prjs_post_oda_error(self, client_with_uow_mock):
        """
        Check the prjs_post method returns the expected error response
        from an error in the ODA
        """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.add.side_effect = IOError("test error")

        # Middleware re-raises exceptions to make visible to tests and servers:
        # https://github.com/encode/starlette/blob/master/starlette/middleware/errors.py#L186
        with pytest.raises(IOError):
            response = client.post(
                f"{PRJS_API_URL}",
                data=TestDataFactory.project(prj_id=None).model_dump_json(),
                headers={"Content-type": "application/json"},
            )
            result = response.json()

            assert result["status"] == HTTPStatus.INTERNAL_SERVER_ERROR
            assert result["title"] == "Internal Server Error"
            assert result["detail"] == "OSError('test error')"
            assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_prjs_oda_pydantic_error(self, client_with_uow_mock):
        """
        Check the prjs_post method returns the expected error response
        if pydantic fails to deserialise the ODA json
        """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.add.side_effect = ValidationError.from_exception_data(
            "Invalid data", line_errors=[]
        )

        response = client.post(
            f"{PRJS_API_URL}",
            data=TestDataFactory.project(prj_id=None).model_dump_json(),
            headers={"Content-type": "application/json"},
        )
        result = response.json()

        assert result["status"] == HTTPStatus.INTERNAL_SERVER_ERROR
        assert result["title"] == "Internal Validation Error"
        assert (
            result["detail"] == "Validation failed when reading from the ODA. "
            "Possible outdated data in the database:\n0 validation "
            "errors for Invalid data\n"
        )
        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestProjectPut:
    def test_prjs_put_success(self, client_with_uow_mock):
        """
        Check the prjs_put method returns the expected response
        """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.__contains__.return_value = True
        project = TestDataFactory.project()
        uow_mock.prjs.add.return_value = project
        uow_mock.prjs.get.return_value = project

        result = client.put(
            f"{PRJS_API_URL}/{project.prj_id}",
            data=project.model_dump_json(),
            headers={"Content-type": "application/json"},
        )

        assert result.status_code == HTTPStatus.OK
        assert_json_is_equal(result.text, project.model_dump_json())

    def test_prjs_put_wrong_identifier(self, client):
        """
        Check the prjs_put method returns the expected error response
        when the identifier in the path doesn't match the prj_id in the SBDefinition
        """
        result = client.put(
            f"{PRJS_API_URL}/00000",
            data=TestDataFactory.project().model_dump_json(),
            headers={"Content-type": "application/json"},
        )

        assert (
            result.json()["detail"]
            == "There is a mismatch between the prj_id in the path for the "
            "endpoint and in the JSON payload"
        )

        assert result.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

    # TODO currently no prj validation
    # @mock.patch("ska_oso_services.odt.api.prjs.validate_prj")
    # def test_sbds_put_value_error(self, mock_validate, client_with_uow_mock):
    #     """
    #     Check the sbds_put method returns the validation error in a response
    #     """
    #     mock_validate.return_value = {"validation_errors": "some validation error"}
    #     project = TestDataFactory.project()
    #
    #     response = client.put(
    #         f"{PRJS_API_URL}/{project.prj_id}",
    #         data=project.model_dump_json(),
    #         headers={"Content-type": "application/json"},
    #     )
    #
    #     assert response.status_code == HTTPStatus.BAD_REQUEST
    #     assert response.json() == {"detail": {
    #         "valid": False,
    #         "messages": {"validation_errors": "some validation error"},
    #     }}

    def test_prjs_put_not_found(self, client_with_uow_mock):
        """
        Check the prjs_put method returns the expected error response
        when the identifier is not found in the ODA.
        """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = ODANotFound(identifier="prj-999")

        project = TestDataFactory.project(prj_id="prj-999")
        resp = client.put(
            f"{PRJS_API_URL}/{project.prj_id}",
            data=project.model_dump_json(),
            headers={"Content-type": "application/json"},
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == "The requested identifier prj-999 could not be found."

    def test_prjs_put_oda_error(self, client_with_uow_mock):
        """
        Check the prjs_put method returns the expected error response
        from an error in the ODA
        """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.__contains__.return_value = True
        uow_mock.prjs.add.side_effect = IOError("test error")

        project = TestDataFactory.project()

        with pytest.raises(IOError):
            resp = client.put(
                f"{PRJS_API_URL}/{project.prj_id}",
                data=project.model_dump_json(),
                headers={"Content-type": "application/json"},
            )
            result = resp.json()["detail"]

            assert result["status"] == HTTPStatus.INTERNAL_SERVER_ERROR
            assert result["title"] == "Internal Server Error"
            assert result["detail"] == "OSError('test error')"
            assert resp.status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestProjectAddSBDefinition:
    def test_prjs_post_sbd_prj_id_not_found(self, client_with_uow_mock):
        """ """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = ODANotFound(identifier="prj-999")
        resp = client.post(
            f"{PRJS_API_URL}/prj-999/ob-1/sbds",
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == "The requested identifier prj-999 could not be found."

    def test_prjs_post_sbd_obs_block_id_not_found(self, client_with_uow_mock):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        project.obs_blocks = []
        uow_mock.prjs.get.return_value = project

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/ob-1/sbds",
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == "Observing Block 'ob-1' not found in Project"

    def test_prjs_post_sbd_oda_error(self, client_with_uow_mock):
        """ """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = IOError("test error")

        with pytest.raises(IOError):
            resp = client.post(
                f"{PRJS_API_URL}/prj-123/ob-1/sbds",
            )

            assert resp.json()["detail"] == "OSError('test error')"
            assert resp.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_prjs_post_sbd_success(self, client_with_uow_mock):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.sbdefinition()
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/{obs_block_id}/sbds",
        )

        assert resp.status_code == HTTPStatus.OK

        expected_response = {
            "sbd": sbd.model_dump(mode="json"),
            "prj": project.model_dump(mode="json"),
        }
        assert expected_response == resp.json()

        args, _ = uow_mock.sbds.add.call_args
        assert args[0].ob_ref == obs_block_id


class TestProjectGenerateSBDefinitions:
    @mock.patch("ska_oso_services.odt.api.prjs.generate_sbds")
    def test_prjs_post_generate_sbd_success(self, mock_generate_sbds, client_with_uow_mock):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.sbdefinition(ob_ref=obs_block_id)
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd

        mock_generate_sbds.return_value = [sbd]

        response = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/generateSBDefinitions",
        )

        assert response.status_code == HTTPStatus.OK

        uow_mock.sbds.add.assert_called_once()
        args, _ = uow_mock.sbds.add.call_args
        assert args[0].ob_ref == obs_block_id
        assert_json_is_equal(response.text, project.model_dump_json())

    def test_prjs_post_generate_sbd_prj_id_not_found(self, client_with_uow_mock):
        """ """
        prj_id = "prj-999"
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = ODANotFound(identifier=prj_id)

        resp = client.post(
            f"{PRJS_API_URL}/{prj_id}/generateSBDefinitions",
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == f"The requested identifier {prj_id} could not be found."

    def test_prjs_post_generate_sbd_oda_error(self, client_with_uow_mock):
        """ """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = IOError("test error")

        with pytest.raises(IOError):
            resp = client.post(
                f"{PRJS_API_URL}/prj-123/generateSBDefinitions",
            )

            assert resp.json()["detail"] == "OSError('test error')"
            assert resp.status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestProjectObsBlockGenerateSBDefinitions:
    @mock.patch("ska_oso_services.odt.api.prjs.generate_sbds")
    def test_prjs_post_ob_generate_sbd_success(self, mock_generate_sbds, client_with_uow_mock):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.sbdefinition(ob_ref=obs_block_id)
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd

        mock_generate_sbds.return_value = [sbd]

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/{obs_block_id}/generateSBDefinitions",
        )

        assert resp.status_code == HTTPStatus.OK
        args, _ = uow_mock.sbds.add.call_args
        assert args[0].ob_ref == obs_block_id

    def test_prjs_post_ob_generate_sbd_prj_id_not_found(self, client_with_uow_mock):
        """ """
        prj_id = "prj-999"
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = ODANotFound(identifier=prj_id)

        resp = client.post(
            f"{PRJS_API_URL}/{prj_id}/obs-block-00001/generateSBDefinitions",
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == f"The requested identifier {prj_id} could not be found."

    def test_prjs_post_ob_generate_sbd_obs_block_id_not_found(self, client_with_uow_mock):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        project.obs_blocks = []
        uow_mock.prjs.get.return_value = project

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/obs-block-00001/generateSBDefinitions",
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == "Observing Block 'obs-block-00001' not found in Project"

    def test_prjs_post_ob_generate_sbd_oda_error(self, client_with_uow_mock):
        """ """
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = IOError("test error")

        with pytest.raises(IOError):
            resp = client.post(
                f"{PRJS_API_URL}/prj-123/obs-block-00001/generateSBDefinitions",
            )

            assert resp.json()["detail"] == "OSError('test error')"
            assert resp.status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestProjectDeleteObservingBlock:
    def test_delete_observing_block_success(self, client_with_uow_mock):
        """
        Check DELETE /prjs/{prj_id}/{obs_block_id} removes the OB and returns updated Project.
        """
        client, uow_mock = client_with_uow_mock
        prj_id = "prj-1234"
        obs_block_id = "ob-5678"
        updated_project = TestDataFactory.project(prj_id=prj_id)
        updated_project.obs_blocks = []
        uow_mock.prjs.delete_observing_block.return_value = None
        uow_mock.prjs.get.return_value = updated_project

        resp = client.delete(f"{PRJS_API_URL}/{prj_id}/{obs_block_id}")
        assert resp.status_code == HTTPStatus.OK
        assert_json_is_equal(resp.text, updated_project.model_dump_json())
        uow_mock.prjs.delete_observing_block.assert_called_once_with(prj_id, obs_block_id)

    def test_delete_observing_integrity_error(self, client_with_uow_mock):
        """
        Check DELETE /prjs/{prj_id}/not-an-ob returns 422 if the ODA method
        raises an ODAIntegrityError.
        """
        client, uow_mock = client_with_uow_mock
        prj_id = "prj-1234"
        bad_ob_id = "not-an-ob"
        uow_mock.prjs.delete_observing_block.side_effect = ODAIntegrityError(
            "ob not linked to prj"
        )

        resp = client.delete(f"{PRJS_API_URL}/{prj_id}/{bad_ob_id}")
        assert resp.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert "ob not linked to prj" in resp.json()["detail"]


class TestCalibratorSweepSBDefinition:
    CAL_SWEEP_INPUT = {
        "obs_start": "2026-06-15T10:00:00",
        "duration_min": 30,
        "primary_dwell_min": 5,
        "secondary_dwell_min": 5,
        "interleave_primary": False,
        "coarse_channel_start": 206,
        "coarse_channel_bandwidth": 96,
        "mode": "VIS",
    }

    @mock.patch("ska_oso_services.odt.api.prjs.generate_cal_sweep_sbd")
    @mock.patch("ska_oso_services.odt.api.prjs.validate_and_raise_exception")
    def test_cal_sweep_generate_success(self, mock_validate, mock_generate, client_with_uow_mock):
        """
        A valid request should persist the generated SBD and return the
        updated Project.
        """
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.lowsbdefinition(without_metadata=True)
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd
        mock_generate.return_value = sbd
        mock_validate.return_value = None

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/{obs_block_id}/generateCalibratorSweepSBDefinition",
            json=self.CAL_SWEEP_INPUT,
        )

        assert resp.status_code == HTTPStatus.OK
        mock_generate.assert_called_once()
        uow_mock.sbds.add.assert_called_once()
        # Check the SBD's ob_ref was set to the observing block
        args, _ = uow_mock.sbds.add.call_args
        assert args[0].ob_ref == obs_block_id

    def test_cal_sweep_prj_not_found(self, client_with_uow_mock):
        """Requesting a non-existent project should return 404."""
        prj_id = "prj-999"
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = ODANotFound(identifier=prj_id)

        resp = client.post(
            f"{PRJS_API_URL}/{prj_id}/ob-1/generateCalibratorSweepSBDefinition",
            json=self.CAL_SWEEP_INPUT,
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == f"The requested identifier {prj_id} could not be found."

    def test_cal_sweep_obs_block_not_found(self, client_with_uow_mock):
        """Requesting a non-existent observing block should return 404."""
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        project.obs_blocks = []
        uow_mock.prjs.get.return_value = project

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/obs-block-00001/generateCalibratorSweepSBDefinition",
            json=self.CAL_SWEEP_INPUT,
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == "Observing Block 'obs-block-00001' not found in Project"

    def test_cal_sweep_oda_error(self, client_with_uow_mock):
        """An ODA error should propagate as a 500."""
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = IOError("test error")

        with pytest.raises(IOError):
            resp = client.post(
                f"{PRJS_API_URL}/prj-123/ob-1/generateCalibratorSweepSBDefinition",
                json=self.CAL_SWEEP_INPUT,
            )

            assert resp.json()["detail"] == "OSError('test error')"
            assert resp.status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestFrequencySweepSBDefinition:
    FREQ_SWEEP_INPUT = {
        "target_name": None,
        "ra_str": "12:30:00",
        "dec_str": "-30:00:00",
        "target_dwell_min": 5,
        "coarse_channel_start": 64,
        "coarse_channel_end": 448,
        "coarse_channel_bandwidth": 96,
        "mode": "VIS",
    }

    @mock.patch("ska_oso_services.odt.api.prjs.generate_frequency_sweep")
    @mock.patch("ska_oso_services.odt.api.prjs.validate_and_raise_exception")
    def test_frequency_sweep_generate_success_ra_dec(
        self, mock_validate, mock_generate, client_with_uow_mock
    ):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.lowsbdefinition(without_metadata=True)
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd
        mock_generate.return_value = sbd
        mock_validate.return_value = None

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/{obs_block_id}/generateFrequencySweepSBDefinition",
            json=self.FREQ_SWEEP_INPUT,
        )

        assert resp.status_code == HTTPStatus.OK, resp.text
        mock_generate.assert_called_once()
        args, kwargs = mock_generate.call_args
        assert args == ()
        target = kwargs["target"]
        assert isinstance(target, Target)
        assert isinstance(target.reference_coordinate, ICRSCoordinates)
        assert target.reference_coordinate.ra_str == self.FREQ_SWEEP_INPUT["ra_str"]
        assert target.reference_coordinate.dec_str == self.FREQ_SWEEP_INPUT["dec_str"]

        uow_mock.sbds.add.assert_called_once()
        saved_sbd, _ = uow_mock.sbds.add.call_args
        assert saved_sbd[0].ob_ref == obs_block_id

    @mock.patch("ska_oso_services.odt.api.prjs.get_coordinates")
    @mock.patch("ska_oso_services.odt.api.prjs.generate_frequency_sweep")
    @mock.patch("ska_oso_services.odt.api.prjs.validate_and_raise_exception")
    def test_frequency_sweep_generate_success_target_name_lookup(
        self, mock_validate, mock_generate, mock_get_coordinates, client_with_uow_mock
    ):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.lowsbdefinition(without_metadata=True)
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd
        mock_generate.return_value = sbd
        mock_validate.return_value = None

        resolved_target = Target(
            target_id="target-123",
            name="M83",
            reference_coordinate=ICRSCoordinates(ra_str="13:37:00", dec_str="-29:51:56"),
        )
        mock_get_coordinates.return_value = resolved_target

        payload = {
            **self.FREQ_SWEEP_INPUT,
            "target_name": "M83",
            "ra_str": None,
            "dec_str": None,
        }

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/{obs_block_id}/generateFrequencySweepSBDefinition",
            json=payload,
        )

        assert resp.status_code == HTTPStatus.OK
        mock_get_coordinates.assert_called_once_with("M83", "equatorial")
        target = mock_generate.call_args.kwargs["target"]
        assert isinstance(target, Target)
        assert target.name == resolved_target.name
        assert target.reference_coordinate == resolved_target.reference_coordinate
        assert target.radial_velocity is not None

    def test_frequency_sweep_prj_not_found(self, client_with_uow_mock):
        prj_id = "prj-999"
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = ODANotFound(identifier=prj_id)

        resp = client.post(
            f"{PRJS_API_URL}/{prj_id}/ob-1/generateFrequencySweepSBDefinition",
            json=self.FREQ_SWEEP_INPUT,
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == f"The requested identifier {prj_id} could not be found."

    def test_frequency_sweep_obs_block_not_found(self, client_with_uow_mock):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        project.obs_blocks = []
        uow_mock.prjs.get.return_value = project

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/obs-block-00001/generateFrequencySweepSBDefinition",
            json=self.FREQ_SWEEP_INPUT,
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == "Observing Block 'obs-block-00001' not found in Project"

    def test_frequency_sweep_requires_target_name_or_ra_dec(self, client_with_uow_mock):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        project.obs_blocks = [ObservingBlock(obs_block_id="ob-1")]
        uow_mock.prjs.get.return_value = project

        payload = {
            **self.FREQ_SWEEP_INPUT,
            "target_name": None,
            "ra_str": None,
            "dec_str": None,
        }
        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/ob-1/generateFrequencySweepSBDefinition",
            json=payload,
        )

        assert resp.status_code == HTTPStatus.BAD_REQUEST
        assert (
            resp.json()["detail"]
            == "Provide either target_name for catalog lookup, or both ra_str "
            "and dec_str for manual target coordinates."
        )


class TestBasicCommissioningSBDefinition:
    BASIC_COMMISSIONING_INPUT = {
        "name": "Basic Commissioning",
        "duration_min": 5,
        "target_name": None,
        "ra_str": "12:30:00",
        "dec_str": "-30:00:00",
        "coarse_channel_start": 64,
        "coarse_channel_bandwidth": 96,
        "mode": "VIS",
    }

    @mock.patch("ska_oso_services.odt.api.prjs.generate_basic_commissioning_sbd")
    @mock.patch("ska_oso_services.odt.api.prjs.validate_and_raise_exception")
    def test_basic_commissioning_generate_success_ra_dec(
        self, mock_validate, mock_generate, client_with_uow_mock
    ):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.lowsbdefinition(without_metadata=True)
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd
        mock_generate.return_value = sbd
        mock_validate.return_value = None

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/{obs_block_id}"
            "/generateBasicCommissioningSBDefinition",
            json=self.BASIC_COMMISSIONING_INPUT,
        )

        assert resp.status_code == HTTPStatus.OK, resp.text
        mock_generate.assert_called_once()
        args, kwargs = mock_generate.call_args
        assert args == ()
        target = kwargs["target"]
        assert isinstance(target, Target)
        assert isinstance(target.reference_coordinate, ICRSCoordinates)
        assert target.reference_coordinate.ra_str == self.BASIC_COMMISSIONING_INPUT["ra_str"]
        assert target.reference_coordinate.dec_str == self.BASIC_COMMISSIONING_INPUT["dec_str"]

        uow_mock.sbds.add.assert_called_once()
        saved_sbd, _ = uow_mock.sbds.add.call_args
        assert saved_sbd[0].ob_ref == obs_block_id

    @mock.patch("ska_oso_services.odt.api.prjs.get_coordinates")
    @mock.patch("ska_oso_services.odt.api.prjs.generate_basic_commissioning_sbd")
    @mock.patch("ska_oso_services.odt.api.prjs.validate_and_raise_exception")
    def test_basic_commissioning_generate_success_target_name_lookup(
        self, mock_validate, mock_generate, mock_get_coordinates, client_with_uow_mock
    ):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.lowsbdefinition(without_metadata=True)
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd
        mock_generate.return_value = sbd
        mock_validate.return_value = None

        resolved_target = Target(
            target_id="target-123",
            name="Centaurus A",
            reference_coordinate=ICRSCoordinates(ra_str="13:25:28", dec_str="-43:01:09"),
        )
        mock_get_coordinates.return_value = resolved_target

        payload = {
            **self.BASIC_COMMISSIONING_INPUT,
            "target_name": "Centaurus A",
            "ra_str": None,
            "dec_str": None,
        }

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/{obs_block_id}"
            "/generateBasicCommissioningSBDefinition",
            json=payload,
        )

        assert resp.status_code == HTTPStatus.OK
        mock_get_coordinates.assert_called_once_with("Centaurus A", "equatorial")
        target = mock_generate.call_args.kwargs["target"]
        assert isinstance(target, Target)
        assert target.name == resolved_target.name
        assert target.reference_coordinate == resolved_target.reference_coordinate

    def test_basic_commissioning_prj_not_found(self, client_with_uow_mock):
        prj_id = "prj-999"
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = ODANotFound(identifier=prj_id)

        resp = client.post(
            f"{PRJS_API_URL}/{prj_id}/ob-1/generateBasicCommissioningSBDefinition",
            json=self.BASIC_COMMISSIONING_INPUT,
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == f"The requested identifier {prj_id} could not be found."

    def test_basic_commissioning_obs_block_not_found(self, client_with_uow_mock):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        project.obs_blocks = []
        uow_mock.prjs.get.return_value = project

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/obs-block-00001"
            "/generateBasicCommissioningSBDefinition",
            json=self.BASIC_COMMISSIONING_INPUT,
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == "Observing Block 'obs-block-00001' not found in Project"

    def test_basic_commissioning_requires_target_name_or_ra_dec(self, client_with_uow_mock):
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        project.obs_blocks = [ObservingBlock(obs_block_id="ob-1")]
        uow_mock.prjs.get.return_value = project

        payload = {
            **self.BASIC_COMMISSIONING_INPUT,
            "target_name": None,
            "ra_str": None,
            "dec_str": None,
        }
        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/ob-1/generateBasicCommissioningSBDefinition",
            json=payload,
        )

        assert resp.status_code == HTTPStatus.BAD_REQUEST
        assert (
            resp.json()["detail"]
            == "Provide either target_name for catalog lookup, or both ra_str "
            "and dec_str for manual target coordinates."
        )

    def test_basic_commissioning_oda_error(self, client_with_uow_mock):
        """An ODA error should propagate as a 500."""
        client, uow_mock = client_with_uow_mock
        uow_mock.prjs.get.side_effect = IOError("test error")

        with pytest.raises(IOError):
            resp = client.post(
                f"{PRJS_API_URL}/prj-123/ob-1/generateBasicCommissioningSBDefinition",
                json=self.BASIC_COMMISSIONING_INPUT,
            )

            assert resp.json()["detail"] == "OSError('test error')"
            assert resp.status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestSurveySBDefinition:
    SURVEY_INPUT = {
        "pointings_file_uri": "hex_relax_beams.sweet_as.csv",
        "centre_frequency_mhz": 155.47,
        "scan_duration_min": 5.0,
        "num_subarray_beams": 2,
        "num_scans": 3,
    }

    @mock.patch("ska_oso_services.odt.api.prjs.generate_gsm_survey_sbds")
    @mock.patch("ska_oso_services.odt.api.prjs.load_pointings")
    def test_survey_generate_success(
        self, mock_load_pointings, mock_generate, client_with_uow_mock
    ):
        """
        A valid request should load pointings, generate SBDs in batches,
        persist them, and return the updated Project.
        """
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.lowsbdefinition(without_metadata=True)
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd
        n_targets = 6
        mock_load_pointings.return_value = [
            Pointing(
                target_id=f"target-{i}",
                name=f"beam_{i}",
                reference_coordinate=ICRSCoordinates(ra_str="0:0:0", dec_str="-90:0:0"),
                fwhm_deg=1.0,
            )
            for i in range(n_targets)
        ]
        mock_generate.return_value = [sbd, sbd]

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/{obs_block_id}/generateGSMSurveySBDefinitions",
            json=self.SURVEY_INPUT,
        )

        assert resp.status_code == HTTPStatus.OK
        mock_load_pointings.assert_called_once_with(
            self.SURVEY_INPUT["pointings_file_uri"], max_rows=maxsize
        )
        mock_generate.assert_called_once()
        assert uow_mock.sbds.add.call_count == 2
        # Check the SBD's ob_ref was set to the observing block
        for call in uow_mock.sbds.add.call_args_list:
            args, _ = call
            assert args[0].ob_ref == obs_block_id

    @mock.patch("ska_oso_services.odt.api.prjs.generate_gsm_survey_sbds")
    @mock.patch("ska_oso_services.odt.api.prjs.load_pointings")
    def test_survey_generate_batches_targets(
        self, mock_load_pointings, mock_generate, client_with_uow_mock
    ):
        """
        When more targets than a single batch, generate_gsm_survey_sbds
        should be called multiple times.
        """
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        obs_block_id = "ob-1"
        project.obs_blocks = [ObservingBlock(obs_block_id=obs_block_id)]
        sbd = TestDataFactory.lowsbdefinition(without_metadata=True)
        uow_mock.prjs.get.return_value = project
        uow_mock.sbds.add.return_value = sbd

        # num_subarray_beams=2 * num_scans=3 = 6 targets per SBD
        # batch_size=50 SBDs * 6 targets = 300 targets per batch
        # 306 targets should produce 2 batches (300 + 6)
        n_targets = 306
        mock_load_pointings.return_value = [
            Pointing(
                target_id=f"target-{i}",
                name=f"beam_{i}",
                reference_coordinate=ICRSCoordinates(ra_str="0:0:0", dec_str="-90:0:0"),
                fwhm_deg=1.0,
            )
            for i in range(n_targets)
        ]
        mock_generate.return_value = [sbd]

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/{obs_block_id}/generateGSMSurveySBDefinitions",
            json=self.SURVEY_INPUT,
        )

        assert resp.status_code == HTTPStatus.OK
        assert mock_generate.call_count == 2

    @mock.patch("ska_oso_services.odt.api.prjs.load_pointings")
    def test_survey_prj_not_found(self, mock_load_pointings, client_with_uow_mock):
        """Requesting a non-existent project should return 404."""
        prj_id = "prj-999"
        client, uow_mock = client_with_uow_mock
        mock_load_pointings.return_value = []
        uow_mock.prjs.get.side_effect = ODANotFound(identifier=prj_id)

        resp = client.post(
            f"{PRJS_API_URL}/{prj_id}/ob-1/generateGSMSurveySBDefinitions",
            json=self.SURVEY_INPUT,
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == f"The requested identifier {prj_id} could not be found."

    @mock.patch("ska_oso_services.odt.api.prjs.load_pointings")
    def test_survey_obs_block_not_found(self, mock_load_pointings, client_with_uow_mock):
        """Requesting a non-existent observing block should return 404."""
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        project.obs_blocks = []
        uow_mock.prjs.get.return_value = project
        mock_load_pointings.return_value = []

        resp = client.post(
            f"{PRJS_API_URL}/{project.prj_id}/obs-block-00001/generateGSMSurveySBDefinitions",
            json=self.SURVEY_INPUT,
        )

        assert resp.status_code == HTTPStatus.NOT_FOUND
        assert resp.json()["detail"] == "Observing Block 'obs-block-00001' not found in Project"

    @mock.patch("ska_oso_services.odt.api.prjs.load_pointings")
    def test_survey_oda_error(self, mock_load_pointings, client_with_uow_mock):
        """An ODA error should propagate as a 500."""
        client, uow_mock = client_with_uow_mock
        mock_load_pointings.return_value = []
        uow_mock.prjs.get.side_effect = IOError("test error")

        with pytest.raises(IOError):
            resp = client.post(
                f"{PRJS_API_URL}/prj-123/ob-1/generateGSMSurveySBDefinitions",
                json=self.SURVEY_INPUT,
            )

            assert resp.json()["detail"] == "OSError('test error')"
            assert resp.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    @mock.patch("ska_oso_services.odt.api.prjs.load_pointings")
    def test_survey_passes_max_rows(self, mock_load_pointings, client_with_uow_mock):
        """When max_rows is set in SurveyInputs, it should be passed through."""
        client, uow_mock = client_with_uow_mock
        project = TestDataFactory.project()
        project.obs_blocks = [ObservingBlock(obs_block_id="ob-1")]
        uow_mock.prjs.get.return_value = project
        mock_load_pointings.return_value = []

        payload = {**self.SURVEY_INPUT, "max_rows": 20}
        client.post(
            f"{PRJS_API_URL}/{project.prj_id}/ob-1/generateGSMSurveySBDefinitions",
            json=payload,
        )

        mock_load_pointings.assert_called_once_with(
            self.SURVEY_INPUT["pointings_file_uri"], max_rows=20
        )
