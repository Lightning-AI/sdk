from unittest import mock

import pytest

from lightning_sdk.api.studio_api import StudioApi
from lightning_sdk.lightning_cloud.openapi import (
    ApiClient,
    Externalv1CloudSpaceInstanceStatus,
    V1CloudSpaceInstanceStartupStatus,
    V1GetCloudSpaceInstanceStatusResponse,
    V1StartCloudSpaceInstanceResponse,
)
from lightning_sdk.machine import Machine


@pytest.fixture()
def api(mocker):
    mocker.patch("lightning_sdk.lightning_cloud.credentials.Auth", new=mock.MagicMock())
    mocker.patch("lightning_sdk.api.studio_api.time.sleep")
    studio_api = StudioApi()
    studio_api._client = mock.MagicMock()
    studio_api._client.cloud_space_service_start_cloud_space_instance.return_value = V1StartCloudSpaceInstanceResponse()
    studio_api._client.cloud_space_service_get_cloud_space_instance_status.return_value = (
        V1GetCloudSpaceInstanceStatusResponse(
            in_use=Externalv1CloudSpaceInstanceStatus(
                cloud_space_instance_id="new",
                startup_status=V1CloudSpaceInstanceStartupStatus(top_up_restore_finished=True),
            )
        )
    )
    return studio_api


def _sent_body(studio_api):
    studio_api._client.cloud_space_service_start_cloud_space_instance.assert_called_once()
    body = studio_api._client.cloud_space_service_start_cloud_space_instance.call_args.args[0]
    return ApiClient().sanitize_for_serialization(body)


@pytest.mark.parametrize("method", ["start_studio", "start_studio_async"])
@pytest.mark.parametrize(
    ("kwargs", "compute_config"),
    [
        ({}, {"name": "cpu-4", "spot": False}),
        ({"no_max_runtime": None}, {"name": "cpu-4", "spot": False}),
        ({"no_max_runtime": False}, {"name": "cpu-4", "spot": False}),
        ({"max_runtime": 3600}, {"name": "cpu-4", "spot": False, "requestedRunDurationSeconds": "3600"}),
        ({"no_max_runtime": True}, {"name": "cpu-4", "spot": False, "noRunDuration": True}),
    ],
)
def test_start_sends_run_duration(api, method, kwargs, compute_config):
    getattr(api, method)("studio", "teamspace", Machine.CPU, **kwargs)

    assert _sent_body(api) == {"computeConfig": compute_config}
