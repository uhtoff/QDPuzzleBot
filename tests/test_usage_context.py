import asyncio
import json
from types import SimpleNamespace

from bot.core import usage
from bot.utils.config import Config


async def test_labels_default_none():
    assert usage.current_labels() == ("none", "none")


async def test_labels_cross_to_thread():
    with usage.usage_context(guild=123, hunt="k3f9qa"):
        assert await asyncio.to_thread(usage.current_labels) == ("123", "k3f9qa")
    assert usage.current_labels() == ("none", "none")


async def test_context_restored_after_block_so_later_tasks_are_unlabelled():
    with usage.usage_context(guild=1, hunt="a"):
        pass

    async def labels():
        return usage.current_labels()

    assert await asyncio.create_task(labels()) == ("none", "none")


async def test_set_current_is_scoped_to_the_task():
    async def child():
        usage.set_current(guild=5, hunt=SimpleNamespace(uid="", id=7))
        return usage.current_labels()

    assert await asyncio.create_task(child()) == ("5", "id:7")
    assert usage.current_labels() == ("none", "none")


def test_hunt_label_falls_back_to_row_id():
    assert usage.hunt_label(SimpleNamespace(uid="", id=42)) == "id:42"
    assert usage.hunt_label(SimpleNamespace(uid="abc123", id=42)) == "abc123"
    assert usage.hunt_label(None) == "none"


def test_guild_accepts_guild_object():
    with usage.usage_context(guild=SimpleNamespace(id=99)):
        assert usage.current_labels()[0] == "99"


def _cfg(tmp_path, data):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data))
    return Config(filename=str(path))


def test_root_user_ids_parsed_as_ints(tmp_path):
    cfg = _cfg(tmp_path, {"web": {"root_user_ids": ["111", 222]}})
    assert cfg.web_root_user_ids == frozenset({111, 222})


def test_metrics_defaults(tmp_path):
    cfg = _cfg(tmp_path, {})
    assert cfg.metrics_enabled is False
    assert cfg.metrics_port == 9101
    assert cfg.metrics_instance == "dev"
    assert cfg.metrics_prometheus_url == "http://127.0.0.1:9090"
    assert cfg.web_root_user_ids == frozenset()


def test_metrics_values_read(tmp_path):
    cfg = _cfg(tmp_path, {"metrics": {"enabled": True, "port": 9200, "instance": "live",
                                      "prometheus_url": "http://x:1"}})
    assert (cfg.metrics_enabled, cfg.metrics_port, cfg.metrics_instance,
            cfg.metrics_prometheus_url) == (True, 9200, "live", "http://x:1")


async def test_empty_guild_or_hunt_is_none():
    with usage.usage_context(guild="", hunt=""):
        assert usage.current_labels() == ("none", "none")
    usage.set_current(guild="", hunt="x")
    assert usage.current_labels() == ("none", "x")


def test_metrics_nested_in_web_warns(tmp_path, caplog):
    with caplog.at_level("WARNING", logger="bot.utils.config"):
        cfg = _cfg(tmp_path, {"web": {"metrics": {"enabled": True}}})
    assert cfg.metrics_enabled is False
    assert "metrics block found inside web; it must be top-level" in caplog.text


def test_top_level_metrics_does_not_warn(tmp_path, caplog):
    with caplog.at_level("WARNING", logger="bot.utils.config"):
        cfg = _cfg(tmp_path, {"web": {}, "metrics": {"enabled": True}})
    assert cfg.metrics_enabled is True
    assert "metrics block found" not in caplog.text
