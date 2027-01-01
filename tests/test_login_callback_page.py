"""A login that cannot finish shows a page saying what the site is, not bare JSON.

puzzbot.com was flagged a third time (2027-01-01) with the warning appearing only after
Discord's redirect. Opened directly, or with a stale link, /api/auth/callback answered
{"error":"invalid_oauth_state"}: nothing for a person, or a reviewer, to go on.
"""
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest

from tests.test_login_next import _client


def _site(name="Puzzbot", contact=""):
    return patch.multiple("bot.web.auth.config", create=True,
                          web_site_name=name, web_contact=contact)


async def _page(resp, status):
    assert resp.status_code == status
    assert resp.headers["Content-Type"].startswith("text/html")
    assert resp.headers["Cache-Control"] == "no-store"
    body = await resp.get_data(as_text=True)
    assert '<meta name="robots" content="noindex">' in body
    assert "A private dashboard for puzzle-hunt teams" in body
    return body


@pytest.mark.parametrize("query", ["", "?code=c", "?code=c&state=wrong"])
async def test_a_direct_or_stale_visit_explains_itself(query):
    client, oauth = _client()
    with oauth, _site(contact="admin@puzzbot.com"), \
         patch("bot.web.auth._exchange_code") as exchange:
        body = await _page(await client.get(f"/api/auth/callback{query}"), 400)
    exchange.assert_not_called()
    assert "<h1>Puzzbot</h1>" in body
    assert "This login link has expired" in body
    assert '<a href="/">Go to the front page</a>' in body
    assert "Contact admin@puzzbot.com." in body


async def test_a_failed_exchange_says_so_and_does_not_sign_in():
    client, oauth = _client("https://dash.example/")
    with oauth, _site():
        login = await client.get("/api/auth/login")
        state = parse_qs(urlparse(login.headers["Location"]).query)["state"][0]
        with patch("bot.web.auth._exchange_code", side_effect=RuntimeError("secret detail")):
            resp = await client.get(f"/api/auth/callback?code=c&state={state}")
        body = await _page(resp, 502)
    assert "Discord could not finish signing you in" in body
    assert "expired" not in body
    assert "secret detail" not in body
    assert '<a href="https://dash.example/">Go to the front page</a>' in body
    assert "Contact" not in body
    async with client.session_transaction() as sess:
        assert "user" not in sess


async def test_config_values_are_escaped_and_the_query_is_not_echoed():
    client, oauth = _client()
    with oauth, _site(name="<b>x</b>", contact="a<i>@example.com"):
        resp = await client.get("/api/auth/callback?code=zzcodezz&state=zzstatezz")
        body = await _page(resp, 400)
    assert "<b>x</b>" not in body and "&lt;b&gt;x&lt;/b&gt;" in body
    assert "a&lt;i&gt;@example.com" in body
    assert "zzcodezz" not in body and "zzstatezz" not in body
