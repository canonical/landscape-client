import logging
import sys

from landscape.client.broker.config import BrokerConfiguration
from landscape.client.monitor.plugin import DataWatcher
from landscape.lib.tag import is_valid_tag_list


class ComputerTags(DataWatcher):
    """Plugin watches config file for changes in computer tags"""

    persist_name = "computer-tags"
    message_type = "computer-tags"
    message_key = "tags"
    run_interval = 3600  # Every hour only when data changed
    run_immediately = True

    def __init__(self, args=None):
        super().__init__()
        if args is None:
            args = sys.argv
        self.args = args  # Defined to specify args in unit tests

    def get_data(self):
        config = self._get_config()
        self._persist.set(
            "registration-destination",
            (config.url, config.account_name),
        )
        tags = config.tags
        if not is_valid_tag_list(tags):
            tags = None
            logging.warning("Invalid tags provided for computer-tags message.")
        return tags

    def _get_config(self):
        config = BrokerConfiguration()
        config.load(self.args)
        return config

    def _reset(self):
        # Server tags are the source of truth, so we keep the baseline on a
        # resync to the same server. We only reset when the destination changed.
        config = self._get_config()
        destination = (config.url, config.account_name)
        if self._persist.get("registration-destination") != destination:
            super()._reset()
