"""Per-guild Discord structure gauges, computed at scrape time (load monitoring, task 7)."""
from types import SimpleNamespace

from prometheus_client import CollectorRegistry

from bot.core import metrics

NAME = "puzzbot_discord_guild_count"


def _guild(gid, categories, channels, roles):
    return SimpleNamespace(
        id=gid,
        categories=[object()] * categories,
        channels=[object()] * channels,
        roles=[object()] * roles,
    )


def _bot(*guilds):
    return SimpleNamespace(guilds=list(guilds))


def _value(registry, guild, kind):
    return registry.get_sample_value(NAME, {"guild": guild, "kind": kind})


def test_collect_reports_each_guild_and_kind_separately():
    # Two guilds with different counts for every kind, so a swap of guilds
    # or of kinds lands on a wrong value and fails.
    bot = _bot(
        _guild(111111, categories=3, channels=40, roles=7),
        _guild(222222, categories=5, channels=90, roles=11),
    )
    registry = CollectorRegistry()
    metrics.install_guild_count_collector(bot, registry=registry)

    assert _value(registry, "111111", "categories") == 3
    assert _value(registry, "111111", "channels") == 40
    assert _value(registry, "111111", "roles") == 7
    assert _value(registry, "222222", "categories") == 5
    assert _value(registry, "222222", "channels") == 90
    assert _value(registry, "222222", "roles") == 11

    collector = metrics.GuildCountCollector(bot)
    samples = [s for fam in collector.collect() for s in fam.samples]
    assert len(samples) == 6


class _RacyGuild:
    """A guild whose ``categories`` raises RuntimeError for the first ``fail_times`` reads.

    Models discord.py's live ``_channels`` dict changing size mid-iteration when
    the event loop creates or deletes a channel while the scrape thread reads it.
    """

    def __init__(self, gid, categories, channels, roles, fail_times):
        self.id = gid
        self._categories = categories
        self._fail_times = fail_times
        self._reads = 0
        self.channels = [object()] * channels
        self.roles = [object()] * roles

    @property
    def categories(self):
        self._reads += 1
        if self._reads <= self._fail_times:
            raise RuntimeError("dictionary changed size during iteration")
        return [object()] * self._categories


def test_failing_guild_does_not_break_scrape_of_other_guilds():
    racy = _RacyGuild(111111, categories=3, channels=40, roles=7, fail_times=10**9)
    healthy = _guild(222222, categories=5, channels=90, roles=11)
    registry = CollectorRegistry()
    metrics.install_guild_count_collector(_bot(racy, healthy), registry=registry)

    # collect() must not raise, so the rest of /metrics still renders.
    assert _value(registry, "222222", "categories") == 5
    assert _value(registry, "222222", "channels") == 90
    assert _value(registry, "222222", "roles") == 11
    assert _value(registry, "111111", "categories") is None
    assert _value(registry, "111111", "channels") is None


def test_categories_read_is_retried_once_on_runtime_error():
    racy = _RacyGuild(111111, categories=3, channels=40, roles=7, fail_times=1)
    registry = CollectorRegistry()
    metrics.install_guild_count_collector(_bot(racy), registry=registry)

    assert _value(registry, "111111", "categories") == 3
    assert _value(registry, "111111", "channels") == 40
    assert _value(registry, "111111", "roles") == 7


def test_install_twice_does_not_raise_or_double_register(caplog):
    # install swallows and logs registration errors, so a missing guard would
    # show up as a logged "failed to register" rather than an exception.
    bot = _bot(_guild(111111, categories=3, channels=40, roles=7))
    registry = CollectorRegistry()
    metrics.install_guild_count_collector(bot, registry=registry)
    with caplog.at_level("ERROR", logger="bot.core.metrics"):
        metrics.install_guild_count_collector(bot, registry=registry)

    assert not caplog.records
    assert _value(registry, "111111", "channels") == 40
