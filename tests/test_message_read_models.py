from unittest.mock import patch


async def test_get_channel_messages_returns_ascending_with_attachments():
    from bot.web import data
    msg_rows = [
        {"id": 2, "author_name": "Bo", "author_avatar": None, "author_id": 5, "kind": 0,
         "content": "second", "embeds": None, "reference_id": None, "created_at": "t2", "edited_at": None},
        {"id": 1, "author_name": "Ann", "author_avatar": None, "author_id": 4, "kind": 0,
         "content": "first", "embeds": '[{"title": "SOLVED!"}]', "reference_id": None,
         "created_at": "t1", "edited_at": None},
    ]
    att_rows = [{"id": 9, "message_id": 2, "filename": "a.png", "content_type": "image/png",
                 "size": 3, "local_path": "1/2/9_a.png", "download_status": 1}]
    with patch("bot.web.data.fetch_all", side_effect=[msg_rows, att_rows]):
        out = await data.get_channel_messages(100, before=None, limit=50)
    assert [m["id"] for m in out] == ["1", "2"]       # ascending for render
    assert out[1]["attachments"][0]["id"] == "9"      # attachment attached to msg 2
    assert out[0]["embeds"] == [{"title": "SOLVED!"}]  # JSON deserialized
    assert out[1]["embeds"] == []                      # NULL embeds -> empty list


async def test_get_hunt_by_channel_id_queries_join():
    from bot.web import data
    with patch("bot.web.data.fetch_one", return_value={"id": 7, "archived": 0}) as f:
        hunt = await data.get_hunt_by_channel_id(100)
    assert hunt["id"] == 7
    assert "JOIN puzzles" in f.call_args.args[0]
    f.assert_called_once()                       # a puzzle hit needs no fallback


async def test_get_hunt_by_channel_id_falls_back_to_hunt_general_channel():
    """Not a puzzle channel: the hunt's own general channel still resolves, so
    the extension's dashboard view can read and post there."""
    from bot.web import data
    with patch("bot.web.data.fetch_one", side_effect=[None, {"id": 8}]) as f:
        hunt = await data.get_hunt_by_channel_id(300)
    assert hunt == {"id": 8}
    sql, params = f.call_args.args
    assert "FROM hunts WHERE channel_id = %s" in sql and params == (300,)


async def test_get_hunt_by_channel_id_none_for_unknown_channel():
    from bot.web import data
    with patch("bot.web.data.fetch_one", side_effect=[None, None, None]):
        assert await data.get_hunt_by_channel_id(999) is None


async def test_get_hunt_by_channel_id_falls_back_to_a_groups_general_chat():
    from bot.web import data
    with patch("bot.web.data.fetch_one", side_effect=[None, None, {"id": 9}]) as f:
        hunt = await data.get_hunt_by_channel_id(500)
    assert hunt == {"id": 9}
    sql, params = f.call_args.args
    assert "tg.chat_channel_id = %s" in sql and params == (500,)
