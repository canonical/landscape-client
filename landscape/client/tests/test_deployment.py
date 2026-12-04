import os
from configparser import ConfigParser
from datetime import datetime
from unittest import TestCase, mock

from landscape.client.deployment import (
    INTERVAL_BOUNDS,
    BaseConfiguration,
    Configuration,
    convert_arg_to_bool,
    generate_computer_title,
    get_versioned_persist,
    init_logging,
)
from landscape.client.snap_http import SnapdResponse
from landscape.client.tests.helpers import LandscapeTest
from landscape.lib.fs import create_text_file, read_text_file


class BabbleConfiguration(BaseConfiguration):
    config_section = "babble"
    default_config_filenames = []

    def make_parser(self):
        parser = super().make_parser()
        parser.add_argument("--whatever", metavar="STUFF")
        return parser


class LoggingTest(LandscapeTest):
    def test_init_logging_file(self):
        """Check init_logging sets proper logging paths."""

        class MyConfiguration(BaseConfiguration):
            quiet = True
            log_dir = "/somepath"
            log_level = "info"  # 20

        with mock.patch("landscape.lib.logging._init_logging") as mock_log:
            init_logging(MyConfiguration(), "fooprog")

        mock_log.assert_called_once_with(
            mock.ANY,
            20,
            "/somepath",
            "fooprog",
            mock.ANY,
            None,
        )


class BaseConfigurationTest(LandscapeTest):
    def setUp(self):
        super().setUp()
        self.reset_config()

    def reset_config(self, configuration_class=None):
        if not configuration_class:

            class MyConfiguration(BaseConfiguration):
                default_config_filenames = []

            configuration_class = MyConfiguration

        self.config_class = configuration_class
        self.config = configuration_class()
        self.parser = self.config.make_parser()

    def write_config_file(self, **kwargs):
        section_name = kwargs.pop("section_name", "client")
        config = "\n".join(
            [f"[{section_name}]"]
            + [f"{key} = {value}" for key, value in kwargs.items()],
        )
        self.config_filename = self.makeFile(config)
        self.config.default_config_filenames[:] = [self.config_filename]

    # config attributes

    def test_section(self):
        self.assertEqual(BaseConfiguration.config_section, "client")

    def test_get(self):
        self.write_config_file(log_level="file")
        self.config.load([])
        self.assertEqual(self.config.get("log_level"), "file")
        self.assertEqual(self.config.get("random_key"), None)

    def test_clone(self):
        """The BaseConfiguration.clone method clones a configuration."""
        self.write_config_file()
        self.config.load(["--data-path", "/some/path"])
        self.config.foo = "bar"
        config2 = self.config.clone()
        self.assertEqual(self.config.data_path, config2.data_path)
        self.assertEqual("bar", config2.foo)

    # config file

    def test_write_configuration(self):
        self.write_config_file(log_level="debug")
        self.config.log_level = "warning"
        self.config.write()
        data = read_text_file(self.config_filename)
        self.assertConfigEqual(data, "[client]\nlog_level = warning")

    def test_load_config_from_option(self):
        """
        Ensure config option of type string shows up in self.config when
        config.load is called.
        """
        filename = self.makeFile("[client]\nhello = world\n")
        self.config.load(["--config", filename])
        self.assertEqual(self.config.hello, "world")

    def test_reload(self):
        """
        Ensure updated options written to config file are surfaced on
        config.reload()
        """
        filename = self.makeFile("[client]\nhello = world1\n")
        self.config.load(["--config", filename])
        create_text_file(filename, "[client]\nhello = world2\n")
        self.config.reload()
        self.assertEqual(self.config.hello, "world2")

    def test_different_config_file_section(self):
        self.reset_config(configuration_class=BabbleConfiguration)
        self.write_config_file(section_name="babble", whatever="yay")
        self.config.load([])
        self.assertEqual(self.config.whatever, "yay")

    # CLI options

    def test_config_file_default(self):
        """Ensure parse_args sets appropriate config file default."""
        options = self.parser.parse_args([])
        self.assertEqual(options.config, "/etc/landscape/client.conf")

        # The default filename isn't actually used.
        filename = self.config.get_config_filename()
        self.assertIs(filename, None)

    def test_data_directory_default(self):
        """Ensure parse_args sets appropriate data_path default."""
        options = self.parser.parse_args([])
        self.assertEqual(options.data_path, "/var/lib/landscape/client/")


class ConfigurationTest(LandscapeTest):
    def setUp(self):
        super().setUp()

        class MyConfiguration(Configuration):
            default_config_filenames = []

        self.config = MyConfiguration()
        self.parser = self.config.make_parser()

    # logging options

    def test_log_file_option(self):
        """Ensure options.log_dir option can be read by parse_args."""
        options = self.parser.parse_args(
            ["--log-dir", "/var/log/my-awesome-log"],
        )
        self.assertEqual(options.log_dir, "/var/log/my-awesome-log")

    def test_log_level_default(self):
        """Ensure options.log_level default is set within parse_args."""
        options = self.parser.parse_args([])
        self.assertEqual(options.log_level, "info")

    def test_log_level_option(self):
        """Ensure options.log_level option can be read by parse_args."""
        options = self.parser.parse_args(["--log-level", "debug"])
        self.assertEqual(options.log_level, "debug")

    def test_quiet_option(self):
        """Ensure options.quiet option can be read by parse_args."""
        options = self.parser.parse_args(["--quiet"])
        self.assertEqual(options.quiet, True)

    def test_quiet_default(self):
        """Ensure options.quiet default is set within parse_args."""
        options = self.parser.parse_args([])
        self.assertEqual(options.quiet, False)

    def test_url_option(self):
        """Ensure options.url option can be read by parse_args."""
        options = self.parser.parse_args(
            ["--url", "http://mylandscape/message-system"],
        )
        self.assertEqual(options.url, "http://mylandscape/message-system")

    def test_url_default(self):
        """Ensure parse_args sets appropriate url default."""
        options = self.parser.parse_args([])
        self.assertEqual(options.url, self.config.DEFAULT_URL)

    def test_interval_within_bounds(self):
        self.config.load(
            ["--flush-interval", str(INTERVAL_BOUNDS["flush_interval"].minimum + 1)],
            accept_nonexistent_default_config=True,
        )
        self.assertEqual(
            self.config.flush_interval,
            INTERVAL_BOUNDS["flush_interval"].minimum + 1,
        )

    def test_interval_below_minimum_is_clamped(self):
        """
        Interval values below their minimum are clamped to it, as too short
        intervals can crash the client.
        """
        self.config.load(
            [
                "--flush-interval",
                str(INTERVAL_BOUNDS["flush_interval"].minimum - 1),
                "--package-monitor-interval",
                str(INTERVAL_BOUNDS["package_monitor_interval"].minimum - 1),
            ],
            accept_nonexistent_default_config=True,
        )
        self.assertEqual(
            self.config.flush_interval,
            INTERVAL_BOUNDS["flush_interval"].minimum,
        )
        self.assertEqual(
            self.config.package_monitor_interval,
            INTERVAL_BOUNDS["package_monitor_interval"].minimum,
        )

    def test_interval_above_maximum_is_clamped(self):
        """Interval values above their maximum are clamped to it."""
        self.config.load(
            [
                "--apt-update-interval",
                str(INTERVAL_BOUNDS["apt_update_interval"].maximum + 1),
            ],
            accept_nonexistent_default_config=True,
        )
        self.assertEqual(
            self.config.apt_update_interval,
            INTERVAL_BOUNDS["apt_update_interval"].maximum,
        )

    def test_interval_from_config_file_is_clamped(self):
        """Interval values read from the config file are clamped too."""
        filename = self.makeFile("[client]\nsnap_monitor_interval = 1\n")
        self.config.load(["--config", filename])
        self.assertEqual(
            self.config.snap_monitor_interval,
            INTERVAL_BOUNDS["snap_monitor_interval"].minimum,
        )

    def test_clamped_interval_is_not_written(self):
        """
        Clamping doesn't change the value stored in the config file, so
        widening the bounds later takes effect without reconfiguring.
        """
        filename = self.makeFile("[client]\nflush_interval = 1\n")
        self.config.load(["--config", filename])
        self.config.write()
        self.assertIn("flush_interval = 1\n", read_text_file(filename))

    def test_warn_out_of_bounds_intervals(self):
        """A warning is logged for each interval outside its bounds."""
        flush_minimum = INTERVAL_BOUNDS["flush_interval"].minimum
        apt_update_maximum = INTERVAL_BOUNDS["apt_update_interval"].maximum
        self.config.load(
            [
                "--flush-interval",
                str(flush_minimum - 1),
                "--apt-update-interval",
                str(apt_update_maximum + 1),
            ],
            accept_nonexistent_default_config=True,
        )
        self.config.warn_out_of_bounds_intervals()
        log = self.logfile.getvalue()
        self.assertIn(
            f"flush_interval is set to {flush_minimum - 1} seconds, below "
            f"the minimum of {flush_minimum}. "
            f"Using {flush_minimum} seconds instead.",
            log,
        )
        self.assertIn(
            f"apt_update_interval is set to {apt_update_maximum + 1} seconds, "
            "above the maximum "
            f"of {apt_update_maximum}. Using {apt_update_maximum} seconds instead.",
            log,
        )

    def test_warn_skips_missing_interval_options(self):
        """Missing interval options are ignored."""
        with mock.patch.object(
            BaseConfiguration,
            "__getattr__",
            side_effect=AttributeError,
        ):
            self.config.warn_out_of_bounds_intervals()

    def test_warn_skips_unset_interval_options(self):
        """Interval options without a value are ignored."""
        self.config.load([], accept_nonexistent_default_config=True)
        self.config.flush_interval = None
        self.config.warn_out_of_bounds_intervals()
        self.assertEqual(self.logfile.getvalue(), "")

    def test_no_warning_for_intervals_within_bounds(self):
        """Nothing is logged when all intervals are within their bounds."""
        self.config.load([], accept_nonexistent_default_config=True)
        self.config.warn_out_of_bounds_intervals()
        self.assertEqual(self.logfile.getvalue(), "")

    def test_ping_url_option(self):
        """Ensure options.ping_url option can be read by parse_args."""
        options = self.parser.parse_args(
            ["--ping-url", "http://mylandscape/ping"],
        )
        self.assertEqual(options.ping_url, "http://mylandscape/ping")

    def test_ping_url_default(self):
        """Ensure parse_args sets appropriate ping_url default."""
        options = self.parser.parse_args([])
        self.assertEqual(
            options.ping_url,
            "http://landscape.canonical.com/ping",
        )

    def test_ssl_public_key_option(self):
        """Ensure options.ssl_public_key option can be read by parse_args."""
        options = self.parser.parse_args(
            ["--ssl-public-key", "/tmp/somekeyfile.ssl"],
        )
        self.assertEqual(options.ssl_public_key, "/tmp/somekeyfile.ssl")

    def test_ssl_public_key_default(self):
        """Ensure parse_args sets appropriate ssl_public_key default."""
        options = self.parser.parse_args([])
        self.assertEqual(options.ssl_public_key, None)

    def test_ssl_client_cert_options(self):
        """The client certificate options can be read by parse_args."""
        options = self.parser.parse_args(
            [
                "--ssl-client-cert",
                "/etc/landscape/client.pem",
                "--ssl-client-private-key",
                "/etc/landscape/client.key",
            ],
        )
        self.assertEqual(options.ssl_client_cert, "/etc/landscape/client.pem")
        self.assertEqual(
            options.ssl_client_private_key,
            "/etc/landscape/client.key",
        )

    def test_warn_deprecated_ssl_public_key_from_command_line(self):
        self.config.load(
            ["-k", "/path/to/ca.crt"],
            accept_nonexistent_default_config=True,
        )
        self.config.warn_deprecated_options()
        self.assertIn(
            "ssl_public_key option (-k/--ssl-public-key) is deprecated",
            self.logfile.getvalue(),
        )
        self.assertIn("Use ssl_ca (--ssl-ca) instead.", self.logfile.getvalue())
        self.assertEqual(self.config.ssl_public_key, "/path/to/ca.crt")

    def test_warn_deprecated_ssl_public_key_from_config_file(self):
        filename = self.makeFile("[client]\nssl_public_key = /path/to/ca.crt\n")
        self.config.load(["--config", filename])
        self.config.warn_deprecated_options()
        self.assertIn(
            "ssl_public_key option (-k/--ssl-public-key) is deprecated",
            self.logfile.getvalue(),
        )
        self.assertEqual(self.config.ssl_public_key, "/path/to/ca.crt")

    def test_no_deprecation_warning_for_unset_ssl_public_key(self):
        self.config.load([], accept_nonexistent_default_config=True)
        for value in (None, ""):
            self.config.ssl_public_key = value
            self.config.warn_deprecated_options()
        self.assertEqual(self.logfile.getvalue(), "")

    def test_ssl_ca_option(self):
        options = self.parser.parse_args(["--ssl-ca", "/path/to/ca.crt"])
        self.assertEqual(options.ssl_ca, "/path/to/ca.crt")
        self.assertIsNone(options.ssl_public_key)

    def test_ssl_ca_and_ssl_public_key_are_separate_config_keys(self):
        filename = self.makeFile(
            "[client]\nssl_ca = /path/to/new.crt\nssl_public_key = /path/to/old.crt\n",
        )
        self.config.load(["--config", filename])
        self.config.write()

        options = ConfigParser()
        options.read(filename)
        self.assertEqual(options.get("client", "ssl_ca"), "/path/to/new.crt")
        self.assertEqual(
            options.get("client", "ssl_public_key"),
            "/path/to/old.crt",
        )

    def test_get_ssl_ca(self):
        self.config.load([], accept_nonexistent_default_config=True)
        cases = [
            (None, None, None),
            (None, "", ""),
            (None, "/old.crt", "/old.crt"),
            ("", "/old.crt", "/old.crt"),
            ("/new.crt", None, "/new.crt"),
            ("/new.crt", "/old.crt", "/new.crt"),
        ]
        for ssl_ca, ssl_public_key, expected in cases:
            with self.subTest(ssl_ca=ssl_ca, ssl_public_key=ssl_public_key):
                self.config.ssl_ca = ssl_ca
                self.config.ssl_public_key = ssl_public_key
                self.assertEqual(self.config.get_ssl_ca(), expected)

    def test_no_deprecation_warning_for_ssl_ca(self):
        self.config.load(
            ["--ssl-ca", "/path/to/ca.crt"],
            accept_nonexistent_default_config=True,
        )
        self.config.warn_deprecated_options()
        self.assertEqual(self.logfile.getvalue(), "")

    def test_warn_ssl_public_key_ignored_when_ssl_ca_is_set(self):
        self.config.load(
            ["--ssl-ca", "/path/to/new.crt", "-k", "/path/to/old.crt"],
            accept_nonexistent_default_config=True,
        )
        self.config.warn_deprecated_options()
        self.assertIn(
            "Both ssl_ca and the deprecated ssl_public_key options are set. "
            "Using ssl_ca and ignoring ssl_public_key.",
            self.logfile.getvalue(),
        )

    def test_ignore_sigint_option(self):
        """Ensure options.ignore_sigint option can be read by parse_args."""
        options = self.parser.parse_args(["--ignore-sigint"])
        self.assertEqual(options.ignore_sigint, True)

    def test_ignore_sigint_default(self):
        """Ensure options.ignore_sigint default is set within parse_args."""
        options = self.parser.parse_args([])
        self.assertEqual(options.ignore_sigint, False)

    # hidden options

    def test_clones_default(self):
        """By default, no clones are started."""
        options = self.parser.parse_args([])
        self.assertEqual(0, options.clones)

    def test_clones_option(self):
        """It's possible to specify additional clones to be started."""
        options = self.parser.parse_args(["--clones", "3"])
        self.assertEqual(3, options.clones)

    # properties

    def test_sockets_path(self):
        """
        The L{Configuration.socket_path} property returns the path to the
        socket directory.
        """
        self.assertEqual(
            "/var/lib/landscape/client/sockets",
            self.config.sockets_path,
        )

    def test_annotations_path(self):
        """
        The L{Configuration.annotations_path} property returns the path to the
        annotations directory.
        """
        self.assertEqual(
            "/var/lib/landscape/client/annotations.d",
            self.config.annotations_path,
        )

    def test_juju_filename(self):
        """
        The L{Configuration.juju_filename} property returns the path to the
        juju info file.
        """
        self.assertEqual(
            "/var/lib/landscape/client/juju-info.json",
            self.config.juju_filename,
        )

    # auto configuration

    @mock.patch("landscape.client.deployment.generate_computer_title")
    @mock.patch("landscape.client.deployment.snap_http")
    def test_auto_configuration(self, mock_snap_http, mock_generate_title):
        """Automatically configures the client."""
        mock_snap_http.get_conf.return_value = SnapdResponse(
            "sync",
            200,
            "OK",
            {"auto-register": {"enabled": True, "configured": False}},
        )
        mock_generate_title.return_value = "ubuntu-123"

        self.assertIsNone(self.config.get("computer_title"))

        self.config.auto_configure()
        self.assertEqual(self.config.get("computer_title"), "ubuntu-123")
        mock_snap_http.set_conf.assert_called_once_with(
            "landscape-client",
            {"auto-register": {"enabled": True, "configured": True}},
        )

    @mock.patch("landscape.client.deployment.snap_http")
    def test_auto_configuration_not_enabled(self, mock_snap_http):
        """The client is not configured."""
        mock_snap_http.get_conf.return_value = SnapdResponse(
            "sync",
            200,
            "OK",
            {"auto-register": {"enabled": False, "configured": False}},
        )

        self.assertIsNone(self.config.get("computer_title"))

        self.config.auto_configure()
        self.assertIsNone(self.config.get("computer_title"))
        mock_snap_http.set_conf.assert_not_called()

    @mock.patch("landscape.client.deployment.snap_http")
    def test_auto_configuration_already_configured(self, mock_snap_http):
        """The client is not re-configured."""
        mock_snap_http.get_conf.return_value = SnapdResponse(
            "sync",
            200,
            "OK",
            {"auto-register": {"enabled": True, "configured": True}},
        )

        self.config.computer_title = "foo-bar"

        self.config.auto_configure()
        self.assertEqual(self.config.get("computer_title"), "foo-bar")
        mock_snap_http.set_conf.assert_not_called()

    @mock.patch("landscape.client.deployment.generate_computer_title")
    @mock.patch("landscape.client.deployment.snap_http")
    def test_auto_configuration_no_title_generated(
        self,
        mock_snap_http,
        mock_generate_title,
    ):
        """The client is not configured."""
        mock_snap_http.get_conf.return_value = SnapdResponse(
            "sync",
            200,
            "OK",
            {"auto-register": {"enabled": True, "configured": False}},
        )
        mock_generate_title.return_value = None

        self.assertIsNone(self.config.get("computer_title"))

        self.config.auto_configure()
        self.assertIsNone(self.config.get("computer_title"))
        mock_snap_http.set_conf.assert_not_called()

    @mock.patch("landscape.client.deployment.generate_computer_title")
    @mock.patch("landscape.client.deployment.snap_http")
    def test_auto_configuration_no_title_generated_retry(
        self,
        mock_snap_http,
        mock_generate_title,
    ):
        """The client is not configured."""
        mock_snap_http.get_conf.return_value = SnapdResponse(
            "sync",
            200,
            "OK",
            {"auto-register": {"enabled": True, "configured": False}},
        )
        mock_generate_title.return_value = None

        self.assertIsNone(self.config.get("computer_title"))

        self.config.auto_configure(retry=True, delay=0.01, max_retries=2)
        assert mock_generate_title.call_count == 2
        self.assertIsNone(self.config.get("computer_title"))
        mock_snap_http.set_conf.assert_not_called()


class GetVersionedPersistTest(LandscapeTest):
    def test_upgrade_service(self):
        class FakeService:
            persist_filename = self.makePersistFile(content="")
            service_name = "monitor"

        mock_monitor = mock.Mock()
        with mock.patch.dict(
            "landscape.client.upgraders.UPGRADE_MANAGERS",
            {"monitor": mock_monitor},
        ):
            persist = get_versioned_persist(FakeService())
            mock_monitor.apply.assert_called_with(persist)

    @mock.patch("landscape.client.deployment.FILE_MODE", 0o666)
    @mock.patch("landscape.client.deployment.DIRECTORY_MODE", 0o700)
    def test_persist_has_file_and_directory_permissions(self):
        class FakeService:
            persist_filename = self.makePersistFile(content="")
            service_name = "monitor"

        mock_monitor = mock.Mock()
        with mock.patch.dict(
            "landscape.client.upgraders.UPGRADE_MANAGERS",
            {"monitor": mock_monitor},
        ):
            persist = get_versioned_persist(FakeService())

        file_name = persist.filename
        directory_name = os.path.dirname(file_name)
        self.assertEqual(0o666, os.stat(file_name).st_mode & 0o777)
        self.assertEqual(0o700, os.stat(directory_name).st_mode & 0o777)


class GenerateComputerTitleTest(TestCase):
    """Tests for the `generate_computer_title` function."""

    @mock.patch("landscape.client.deployment.subprocess")
    @mock.patch("landscape.client.deployment.get_active_device_info")
    @mock.patch("landscape.client.deployment.get_fqdn")
    @mock.patch("landscape.client.deployment.get_snap_info")
    def test_generate_computer_title(
        self,
        mock_snap_info,
        mock_fqdn,
        mock_active_device_info,
        mock_subprocess,
    ):
        """Returns a computer title matching `computer-title-pattern`."""
        mock_snap_info.return_value = {
            "serial": "f315cab5-ba74-4d3c-be85-713406455773",
            "model": "generic-classic",
            "brand": "generic",
        }
        mock_fqdn.return_value = "terra"
        mock_active_device_info.return_value = [
            {
                "interface": "wlp108s0",
                "ip_address": "192.168.0.104",
                "mac_address": "5c:80:b6:99:42:8d",
                "broadcast_address": "192.168.0.255",
                "netmask": "255.255.255.0",
            },
        ]
        mock_subprocess.run.return_value.stdout = """
[{
  "id" : "terra",
  "class" : "system",
  "claimed" : true,
  "handle" : "DMI:0002",
  "description" : "Convertible",
  "product" : "HP EliteBook x360 1030 G4 (8TK37UC#ABA)",
  "vendor" : "HP",
  "serial" : "ABCDE"
}]
"""

        title = generate_computer_title(
            {
                "enabled": True,
                "configured": False,
                "computer-title-pattern": "${model:8:7}-${serial:0:8}",
                "wait-for-serial-as": True,
                "wait-for-hostname": True,
            },
        )
        self.assertEqual(title, "classic-f315cab5")

    @mock.patch("landscape.client.deployment.debug")
    @mock.patch("landscape.client.deployment.get_snap_info")
    def test_generate_computer_title_wait_for_serial_no_serial_assertion(
        self,
        mock_snap_info,
        mock_debug,
    ):
        """Returns `None`."""
        mock_snap_info.return_value = {}

        title = generate_computer_title(
            {
                "enabled": True,
                "configured": False,
                "computer-title-pattern": "${model:8:7}-${serial:0:8}",
                "wait-for-serial-as": True,
                "wait-for-hostname": True,
            },
        )
        self.assertIsNone(title)
        mock_debug.assert_called_once_with(
            "No serial assertion in snap info {}, waiting...",
        )

    @mock.patch("landscape.client.deployment.debug")
    @mock.patch("landscape.client.deployment.get_fqdn")
    @mock.patch("landscape.client.deployment.get_snap_info")
    def test_generate_computer_title_wait_for_hostname(
        self,
        mock_snap_info,
        mock_fqdn,
        mock_debug,
    ):
        """Returns `None`."""
        mock_snap_info.return_value = {
            "serial": "f315cab5-ba74-4d3c-be85-713406455773",
            "model": "generic-classic",
            "brand": "generic",
        }
        mock_fqdn.return_value = "localhost"

        title = generate_computer_title(
            {
                "enabled": True,
                "configured": False,
                "computer-title-pattern": "${model:8:7}-${serial:0:8}",
                "wait-for-serial-as": True,
                "wait-for-hostname": True,
            },
        )
        self.assertIsNone(title)
        mock_debug.assert_called_once_with("Waiting for hostname...")

    @mock.patch("landscape.client.deployment.subprocess")
    @mock.patch("landscape.client.deployment.get_active_device_info")
    @mock.patch("landscape.client.deployment.get_fqdn")
    @mock.patch("landscape.client.deployment.get_snap_info")
    def test_generate_computer_title_no_nic(
        self,
        mock_snap_info,
        mock_fqdn,
        mock_active_device_info,
        mock_subprocess,
    ):
        """Returns a title (almost) matching `computer-title-pattern`."""
        mock_snap_info.return_value = {
            "serial": "f315cab5-ba74-4d3c-be85-713406455773",
            "model": "generic-classic",
            "brand": "generic",
        }
        mock_fqdn.return_value = "terra"
        mock_active_device_info.return_value = []
        mock_subprocess.run.return_value.stdout = """
[{
  "id" : "terra",
  "class" : "system",
  "claimed" : true,
  "handle" : "DMI:0002",
  "description" : "Convertible",
  "product" : "HP EliteBook x360 1030 G4 (8TK37UC#ABA)",
  "vendor" : "HP",
  "serial" : "ABCDE"
}]
"""

        title = generate_computer_title(
            {
                "enabled": True,
                "configured": False,
                "computer-title-pattern": "${serialno:1}-${ip}",
                "wait-for-serial-as": True,
                "wait-for-hostname": True,
            },
        )
        self.assertEqual(title, "BCDE-")

    @mock.patch("landscape.client.deployment.subprocess")
    @mock.patch("landscape.client.deployment.get_active_device_info")
    @mock.patch("landscape.client.deployment.get_fqdn")
    @mock.patch("landscape.client.deployment.get_snap_info")
    def test_generate_computer_title_with_missing_data(
        self,
        mock_snap_info,
        mock_fqdn,
        mock_active_device_info,
        mock_subprocess,
    ):
        """Returns the default title `hostname`."""
        mock_snap_info.return_value = {}
        mock_fqdn.return_value = "localhost"
        mock_active_device_info.return_value = []
        mock_subprocess.run.return_value.stdout = "[{}]"

        title = generate_computer_title(
            {
                "enabled": True,
                "configured": False,
                "computer-title-pattern": "${mac}${serialno}",
                "wait-for-serial-as": False,
                "wait-for-hostname": False,
            },
        )
        self.assertEqual(title, "localhost")

    @mock.patch("landscape.client.deployment.datetime")
    @mock.patch("landscape.client.deployment.subprocess")
    @mock.patch("landscape.client.deployment.get_active_device_info")
    @mock.patch("landscape.client.deployment.get_fqdn")
    @mock.patch("landscape.client.deployment.get_snap_info")
    def test_generate_computer_title_with_date(
        self,
        mock_snap_info,
        mock_fqdn,
        mock_active_device_info,
        mock_subprocess,
        mock_datetime,
    ):
        """Returns a computer title matching `computer-title-pattern`."""
        mock_snap_info.return_value = {}
        mock_fqdn.return_value = "localhost"
        mock_active_device_info.return_value = []
        mock_subprocess.run.return_value.stdout = "[{}]"
        mock_datetime.now.return_value = datetime(2024, 1, 2, 0, 0, 0)

        title = generate_computer_title(
            {
                "enabled": True,
                "configured": False,
                "computer-title-pattern": "${datetime:0:4}-machine",
                "wait-for-serial-as": False,
                "wait-for-hostname": False,
            },
        )
        self.assertEqual(title, "2024-machine")


class ArgConversionTest(LandscapeTest):
    """Tests for `convert_arg_to_bool` function"""

    def test_true_values(self):
        TRUTHY_VALUES = {"true", "yes", "y", "1", "on", "TRUE", "Yes"}
        for t in TRUTHY_VALUES:
            val = convert_arg_to_bool(t)
            self.assertTrue(val)

    def test_false_values(self):
        FALSY_VALUES = {"false", "no", "n", "0", "off", "FALSE", "No"}
        for f in FALSY_VALUES:
            val = convert_arg_to_bool(f)
            self.assertFalse(val)

    @mock.patch("landscape.client.deployment.info")
    def test_invalid_values(self, logging):
        INVALID_VALUES = {"invalid", "truthy", "2", "exit"}
        for i in INVALID_VALUES:
            val = convert_arg_to_bool(i)
            logging.assert_called_with(
                "Error. Invalid boolean provided in config or parameters. "
                + "Defaulting to False.",
            )
            self.assertFalse(val)
