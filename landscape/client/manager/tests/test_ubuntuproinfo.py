import json
import multiprocessing
import os
import tempfile
from datetime import datetime, timedelta, timezone
from unittest import mock

from landscape.client.manager.ubuntuproinfo import (
    UbuntuProInfo,
    get_ubuntu_pro_info,
    uastatus,
)
from landscape.client.tests.helpers import LandscapeTest, ManagerHelper


def uastatus_mock_maker(ret_val):
    def uastatus_mock(q):
        q.put(ret_val)

    return uastatus_mock


class UbuntuProInfoTest(LandscapeTest):
    """Ubuntu Pro info plugin tests."""

    helpers = [ManagerHelper]

    def setUp(self):
        super().setUp()
        self.mstore = self.broker_service.message_store
        self.mstore.set_accepted_types(["ubuntu-pro-info"])

        """Mock value that `ua.status` will return"""
        self.mock_status_value = {
            "attached": True,
            "contract": {"id": "fake_contract_id"},
            "services": [
                {
                    "available": "yes",
                    "entitled": "yes",
                    "name": "anbox-cloud",
                    "status": "disabled",
                },
                {
                    "available": "yes",
                    "entitled": "yes",
                    "name": "landscape",
                    "status": "disabled",
                },
            ],
        }

        self.mock_status_value_no_pro = {
            "attached": False,
            "contract": {"id": "fake_contract_id"},
            "services": [
                {
                    "available": "yes",
                    "name": "anbox-cloud",
                    "status": "disabled",
                },
                {
                    "available": "yes",
                    "name": "landscape",
                    "status": "disabled",
                },
            ],
        }

        self.ctx = multiprocessing.get_context("fork")

        self.addCleanup(mock.patch.stopall)

    def test_uastatus(self):
        mock.patch.stopall()
        self.assertFalse(isinstance(uastatus, mock.Mock))
        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.get_pro_status"
        ) as mock_status:
            mock_status.return_value = self.mock_status_value
            q = self.ctx.Queue()
            uastatus(q)
            pro_info = q.get(timeout=30)

            self.assertEqual(self.mock_status_value, pro_info)

    def test_ubuntu_pro_info(self):
        """Tests calling `ua status`."""
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self.mock_status_value),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertTrue(len(messages) > 0)
        self.assertTrue("ubuntu-pro-info" in messages[0])
        self.assertEqual(
            json.dumps(self.mock_status_value, separators=(",", ":"), default=str),
            messages[0]["ubuntu-pro-info"],
        )

        result = json.loads(messages[0]["ubuntu-pro-info"])
        self.assertTrue(result["attached"])

    def test_serializable(self):
        """
        Tests calling `pro status` when datetimes are not serialized
        and verifies it gets serialized.
        """
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        fake_val = {
            "effective": datetime.now(timezone.utc) - timedelta(days=30),
            "expires": datetime.now(timezone.utc) + timedelta(days=30),
        }

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(fake_val),
        ):
            plugin.run()

        expected = fake_val
        expected["expires"] = expected["expires"].isoformat()
        expected["effective"] = expected["effective"].isoformat()

        messages = self.mstore.get_pending_messages()
        self.assertTrue(len(messages) > 0)
        self.assertTrue("ubuntu-pro-info" in messages[0])
        self.assertEqual(
            json.dumps(expected, separators=(",", ":"), default=str),
            messages[0]["ubuntu-pro-info"],
        )

    def test_serializable_already(self):
        """
        Tests calling `pro status` with serialized data and verifies
        data does not change.
        """
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        effective = datetime.now(timezone.utc) - timedelta(days=30)
        expires = datetime.now(timezone.utc) + timedelta(days=30)
        effective = effective.isoformat()
        expires = expires.isoformat()

        fake_val = {
            "effective": effective,
            "expires": expires,
        }

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(fake_val),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertTrue(len(messages) > 0)
        self.assertTrue("ubuntu-pro-info" in messages[0])
        self.assertEqual(
            json.dumps(fake_val, separators=(",", ":"), default=str),
            messages[0]["ubuntu-pro-info"],
        )

    def test_ubuntu_pro_info_no_pro(self):
        """Tests calling `pro status` when it is not installed."""
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self.mock_status_value_no_pro),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertTrue(len(messages) > 0)
        self.assertTrue("ubuntu-pro-info" in messages[0])
        self.assertEqual(
            json.dumps(
                self.mock_status_value_no_pro,
                separators=(",", ":"),
                default=str,
            ),
            messages[0]["ubuntu-pro-info"],
        )

        result = json.loads(messages[0]["ubuntu-pro-info"])
        self.assertFalse(result["attached"])

    def test_error_getting_pro(self):
        """Tests calling `pro status` when it is not installed."""
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.multiprocessing",
        ) as mock_mp:
            mock_queue = mock.Mock()
            mock_queue.return_value.get.side_effect = Exception
            mock_mp.get_context.return_value.Queue = mock_queue
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertTrue(len(messages) > 0)
        self.assertTrue("ubuntu-pro-info" in messages[0])
        self.assertIn("errors", messages[0]["ubuntu-pro-info"])

    def test_get_ubuntu_pro_info_core(self):
        """In Ubuntu Core, there is no pro info, so mock the minimum necessary
        parameters to register with Server.
        """
        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.IS_CORE",
            new="1",
        ):
            ubuntu_pro_info = get_ubuntu_pro_info()

        def datetime_is_aware(d):
            """https://docs.python.org/3/library/datetime.html#determining-if-an-object-is-aware-or-naive"""  # noqa
            return d.tzinfo is not None and d.tzinfo.utcoffset(d) is not None

        self.assertIn("effective", ubuntu_pro_info)
        self.assertIn("expires", ubuntu_pro_info)
        contract = ubuntu_pro_info["contract"]
        self.assertIn("landscape", contract["products"])

        expires = datetime.fromisoformat(ubuntu_pro_info["expires"])
        effective = datetime.fromisoformat(ubuntu_pro_info["effective"])
        self.assertTrue(datetime_is_aware(expires))
        self.assertTrue(datetime_is_aware(effective))

    def test_persistence_unchanged_data(self):
        """If data hasn't changed, a new message is not sent"""
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self.mock_status_value),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertEqual(1, len(messages))
        self.assertTrue("ubuntu-pro-info" in messages[0])
        self.assertEqual(
            json.dumps(self.mock_status_value, separators=(",", ":"), default=str),
            messages[0]["ubuntu-pro-info"],
        )

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self.mock_status_value),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertEqual(1, len(messages))

    def test_persistence_changed_data(self):
        """New data will be sent in a new message in the queue"""
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self.mock_status_value),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertEqual(1, len(messages))
        self.assertTrue("ubuntu-pro-info" in messages[0])
        self.assertEqual(
            json.dumps(self.mock_status_value, separators=(",", ":"), default=str),
            messages[0]["ubuntu-pro-info"],
        )

        new_mock_status_value = self.mock_status_value
        new_mock_status_value["warnings"] = "fake_warning"
        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self.mock_status_value),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertEqual(2, len(messages))
        self.assertEqual(
            json.dumps(new_mock_status_value, separators=(",", ":"), default=str),
            messages[1]["ubuntu-pro-info"],
        )

    def test_persistence_reset(self):
        """Resetting the plugin will allow a message with identical data to
        be sent"""
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self.mock_status_value),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertEqual(1, len(messages))
        self.assertTrue("ubuntu-pro-info" in messages[0])
        self.assertEqual(
            json.dumps(self.mock_status_value, separators=(",", ":"), default=str),
            messages[0]["ubuntu-pro-info"],
        )

        plugin._reset()

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self.mock_status_value),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertEqual(2, len(messages))
        self.assertTrue("ubuntu-pro-info" in messages[1])
        self.assertEqual(
            json.dumps(self.mock_status_value, separators=(",", ":"), default=str),
            messages[1]["ubuntu-pro-info"],
        )

    def _contracts_503_status(self):
        """Error document produced by a contracts-service 503."""
        return {
            "errors": [
                {
                    "message": "Ubuntu Pro contracts service unavailable",
                    "message_code": "contracts-service-unavailable",
                    "service": "uaclient",
                    "type": "system",
                },
            ],
            "result": "failure",
        }

    def test_contracts_unavailable_keeps_previous_data(self):
        """A contracts 503 report reuses the persisted data instead of
        sending the error document."""
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self.mock_status_value),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertEqual(1, len(messages))

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(self._contracts_503_status()),
        ):
            with self.assertLogs(level="WARNING") as logged:
                plugin.run()

        self.assertTrue(
            any("using previous data" in line for line in logged.output),
        )

        messages = self.mstore.get_pending_messages()
        self.assertEqual(1, len(messages))
        persist = plugin._persist
        assert persist is not None
        self.assertEqual(
            json.dumps(self.mock_status_value, separators=(",", ":"), default=str),
            persist.get("data"),
        )

    def test_contracts_unavailable_without_previous_data(self):
        """A contracts 503 with no persisted data sends the error document."""
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        status = self._contracts_503_status()
        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(status),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertEqual(1, len(messages))
        self.assertEqual(
            json.dumps(status, separators=(",", ":"), default=str),
            messages[0]["ubuntu-pro-info"],
        )

    def test_other_failure_is_sent(self):
        """A failure that is not a contracts 503 is reported normally."""
        plugin = UbuntuProInfo()
        self.manager.add(plugin)

        tools_error = {
            "errors": [
                {
                    "message": "Issue processing pro info.",
                    "message_code": "tools-error",
                    "service": None,
                    "type": "system",
                },
            ],
            "result": "failure",
        }

        with mock.patch(
            "landscape.client.manager.ubuntuproinfo.uastatus",
            new=uastatus_mock_maker(tools_error),
        ):
            plugin.run()

        messages = self.mstore.get_pending_messages()
        self.assertEqual(1, len(messages))
        self.assertEqual(
            json.dumps(tools_error, separators=(",", ":"), default=str),
            messages[0]["ubuntu-pro-info"],
        )

    @mock.patch.multiple(
        "landscape.client.manager.ubuntuproinfo",
        IS_SNAP=True,
        UA_DATA_DIR=tempfile.gettempdir(),
    )
    def test_pro_status_file_read_for_snap(self):
        """The snap should read the status file instead of calling `pro`."""
        temp_file_path = os.path.join(tempfile.gettempdir(), "status.json")
        with open(temp_file_path, "w") as fp:
            mocked_info = {
                "_schema_version": "0.1",
                "account": {
                    "created_at": "2024-01-08T13:26:52+00:00",
                    "external_account_ids": [],
                    "id": "zYxWvU_sRqPoNmLkJiHgFeDcBa9876543210ZyXwVuTsRqPon",
                    "name": "jane.doe@example.com",
                },
                "foo": "bar",
            }
            json.dump(mocked_info, fp)

        ubuntu_pro_info = get_ubuntu_pro_info()
        del mocked_info["foo"]
        self.assertEqual(mocked_info, ubuntu_pro_info)

        os.remove(temp_file_path)

    @mock.patch.multiple(
        "landscape.client.manager.ubuntuproinfo",
        IS_SNAP=True,
        UA_DATA_DIR="/i/do/not/exist",
    )
    def test_pro_status_file_not_found_for_snap(self):
        """The snap will return {} if the status file is not found."""
        ubuntu_pro_info = get_ubuntu_pro_info()
        self.assertEqual({}, ubuntu_pro_info)

    def test_mock_info_sent_for_core_snap(self):
        """
        Ensure that a Core snap still receives mocked ubuntu pro info even if
        the snap generally doesn't support *real* ubuntu pro info
        """
        with mock.patch.multiple(
            "landscape.client.manager.ubuntuproinfo",
            IS_CORE=True,
            IS_SNAP=True,
        ):
            ubuntu_pro_info = get_ubuntu_pro_info()

        self.assertIn("effective", ubuntu_pro_info)
        self.assertIn("expires", ubuntu_pro_info)
        contract = ubuntu_pro_info["contract"]
        self.assertIn("landscape", contract["products"])
