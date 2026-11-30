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
