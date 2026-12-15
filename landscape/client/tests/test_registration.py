"""Unit tests for registration utility functions."""

from unittest import TestCase, mock

from landscape.client.exchange import ServerResponse
from landscape.client.registration import (
    ClientRegistrationInfo,
    RegistrationException,
    register,
)
from landscape.lib.fetch import HTTPCodeError, TransportError


class ClientRegistrationInfoTestCase(TestCase):
    def setUp(self):
        super().setUp()
        for function in (
            "get_namespaced_machine_id",
            "get_vm_info",
            "get_container_info",
            "get_fqdn",
        ):
            mock.patch(f"landscape.client.registration.{function}").start()
        mock.patch(
            "landscape.client.registration.get_ubuntu_pro_info",
            return_value={},
        ).start()
        self.addCleanup(mock.patch.stopall)

    def make_identity(self, is_reregistration):
        return mock.Mock(
            access_group="",
            account_name="testy",
            authenticated_attach_code=None,
            computer_title="Test Computer",
            hostagent_uid=None,
            installation_request_id=None,
            is_reregistration=is_reregistration,
            registration_key=None,
            tags="config-file-tag",
        )

    def test_from_identity_retains_tags_for_initial_registration(self):
        identity = self.make_identity(is_reregistration=False)
        client_info = ClientRegistrationInfo.from_identity(identity)
        self.assertEqual(client_info.tags, "config-file-tag")

    def test_from_identity_omits_tags_for_reregistration(self):
        identity = self.make_identity(is_reregistration=True)
        client_info = ClientRegistrationInfo.from_identity(identity)
        self.assertIsNone(client_info.tags)


class RegisterTestCase(TestCase):
    """Tests for the `register` function."""

    def setUp(self):
        super().setUp()

        self.exchange_messages_mock = mock.patch(
            "landscape.client.registration.exchange_messages"
        ).start()

        self.addCleanup(mock.patch.stopall)

    def test_success(self):
        """A successful registration call results in a `RegistationInfo`
        object.
        """
        client_info = ClientRegistrationInfo(
            access_group="",
            account_name="testy",
            computer_title="Test Computer",
        )

        self.exchange_messages_mock.return_value = ServerResponse(
            "3.2",
            b"thisisaserveruuid",
            [{"type": "set-id", "id": "mysecureid", "insecure-id": 1}],
        )
        registration_info = register(
            client_info,
            "https://my-server.local/message-system",
        )

        self.assertEqual(registration_info.insecure_id, 1)
        self.assertEqual(registration_info.secure_id, "mysecureid")
        self.assertEqual(registration_info.server_uuid, b"thisisaserveruuid")

    def test_ssl_client_cert_passed_to_exchange(self):
        """The client certificate options are passed to the exchange."""
        client_info = ClientRegistrationInfo(
            access_group="",
            account_name="testy",
            computer_title="Test Computer",
        )
        self.exchange_messages_mock.return_value = ServerResponse(
            "3.2",
            b"thisisaserveruuid",
            [{"type": "set-id", "id": "mysecureid", "insecure-id": 1}],
        )

        register(
            client_info,
            "https://my-server.local/message-system",
            ssl_client_cert="/etc/landscape/client.pem",
            ssl_client_private_key="/etc/landscape/client.key",
        )

        kwargs = self.exchange_messages_mock.call_args.kwargs
        self.assertEqual(kwargs["ssl_client_cert"], "/etc/landscape/client.pem")
        self.assertEqual(
            kwargs["ssl_client_private_key"],
            "/etc/landscape/client.key",
        )

    def test_exchange_http_code_error_404(self):
        """If a 404 is raised during the message exchange, a
        `RegistrationException` is raised.
        """
        client_info = ClientRegistrationInfo(
            access_group="",
            account_name="testy",
            computer_title="Test Computer",
        )

        self.exchange_messages_mock.side_effect = HTTPCodeError(http_code=404, body="")

        with self.assertRaises(RegistrationException):
            register(client_info, "https://my-server.local/message-system")

    def test_exchange_http_code_error_non_404(self):
        """If a non-404 is raised during the message exchange, it is re-raised."""
        client_info = ClientRegistrationInfo(
            access_group="",
            account_name="testy",
            computer_title="Test Computer",
        )

        self.exchange_messages_mock.side_effect = HTTPCodeError(http_code=400, body="")

        with self.assertRaises(HTTPCodeError):
            register(client_info, "https://my-server.local/message-system")

    def test_exchange_pycurl_error_ssl(self):
        """If a pycurl SSL exception is raised during the message exchange, a
        `RegistrationException` is raised.
        """
        client_info = ClientRegistrationInfo(
            access_group="",
            account_name="testy",
            computer_title="Test Computer",
        )

        self.exchange_messages_mock.side_effect = TransportError(
            error_code=60,
            message="",
        )

        with self.assertRaises(RegistrationException):
            register(client_info, "https://my-server.local/message-system")

    def test_exchange_pycurl_error_non_ssl(self):
        """If a pycurl non-SSL exception is raised during the message exchange,
        it is re-raised.
        """
        client_info = ClientRegistrationInfo(
            access_group="",
            account_name="testy",
            computer_title="Test Computer",
        )

        self.exchange_messages_mock.side_effect = TransportError(
            error_code=61,
            message="",
        )

        with self.assertRaises(TransportError):
            register(client_info, "https://my-server.local/message-system")

    def test_no_messages(self):
        """If there are no messages in the server's response, a
        `RegistrationException` is raised.
        """
        client_info = ClientRegistrationInfo(
            access_group="",
            account_name="testy",
            computer_title="Test Computer",
        )

        self.exchange_messages_mock.return_value = ServerResponse(
            "3.2",
            server_uuid=b"thisisaserveruuid",
            messages=[],
        )

        with self.assertRaises(RegistrationException) as exc_context:
            register(client_info, "https://my-server.local/message-system")

        self.assertIn("No messages", str(exc_context.exception))

    def test_no_set_id_message(self):
        """If there's no 'set-id' message in the server's response, a
        `RegistrationException` is raised.
        """
        client_info = ClientRegistrationInfo(
            access_group="",
            account_name="testy",
            computer_title="Test Computer",
        )

        self.exchange_messages_mock.return_value = ServerResponse(
            "3.2",
            server_uuid=b"thisisaserveruuid",
            messages=[{"type": "unknown-message-type"}],
        )

        with self.assertRaises(RegistrationException) as exc_context:
            register(client_info, "https://my-server.local/message-system")

        self.assertIn("Did not receive ID", str(exc_context.exception))

    def test_exchange_pycurl_error_gnutls_depth_limit(self):
        """If a pycurl error 35 with GnuTLS depth limit -101 occurs, it is caught
        and a helpful RegistrationException is raised.
        """
        client_info = ClientRegistrationInfo(
            access_group="",
            account_name="testy",
            computer_title="Test Computer",
        )

        self.exchange_messages_mock.side_effect = TransportError(
            error_code=35,
            message="server cert verify failed: -101",
        )

        with self.assertRaises(RegistrationException) as exc_context:
            register(client_info, "https://my-server.local/message-system")

        self.assertIn("GnuTLS depth limit", str(exc_context.exception))
        self.assertIn("--http-client urllib", str(exc_context.exception))
