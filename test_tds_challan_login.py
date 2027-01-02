"""B-140 — TDS/TCS challan flows must log in with the client's own TDS login.

The 2026-12-09 failure: a TDS-only deductor (TAN, TDS username/password, no
Income Tax password) ran Download TDS/TCS Challans and the auth helper was
handed an empty password, so the portal's Continue button never enabled and
the run ended with "Could not reach dashboard after 4 submit attempts."
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vault import portal_login


def _client(**kw):
    base = {"pan": "ABCD12345E", "password": "", "tds_username": "",
            "tds_password": "", "traces_username": "", "traces_password": ""}
    base.update(kw)
    return base


def test_tds_flow_uses_the_tds_login_not_the_income_tax_password():
    c = _client(password="", tds_username="TDSUSER01", tds_password="tdspass")
    assert portal_login(c, "tds") == ("TDSUSER01", "tdspass")


def test_tds_flow_prefers_the_tds_login_over_an_income_tax_password():
    c = _client(password="itpass", tds_username="TDSUSER01", tds_password="tdspass")
    assert portal_login(c, "tds") == ("TDSUSER01", "tdspass")


def test_tds_flow_never_falls_back_to_the_income_tax_login():
    """TDS must not reuse the Income Tax login (F-77)."""
    c = _client(password="itpass")
    assert portal_login(c, "tds") == ("", "")
    assert portal_login(c, "tds") != ("ABCD12345E", "itpass")


def test_tds_flow_with_no_password_at_all_stays_empty():
    """Never invent a password — the login helper fails fast on a blank one."""
    assert portal_login(_client(), "tds")[1] == ""


def test_traces_flow_uses_only_the_traces_login():
    c = _client(
        password="itpass",
        tds_username="TDSUSER01", tds_password="tdspass",
        traces_username="TRACESUSER01", traces_password="tracespass",
    )
    assert portal_login(c, "traces") == ("TRACESUSER01", "tracespass")
    # Missing TRACES login never borrows the TDS or Income Tax login.
    assert portal_login(_client(password="itpass", tds_username="TDSUSER01",
                                tds_password="tdspass"), "traces") == ("", "")


def test_income_tax_flow_is_unchanged():
    c = _client(pan="AABCP1234F", password="itpass",
                tds_username="TDSUSER01", tds_password="tdspass",
                traces_username="TRACESUSER01", traces_password="tracespass")
    assert portal_login(c) == ("AABCP1234F", "itpass")
    assert portal_login(c, "income_tax") == ("AABCP1234F", "itpass")


def test_blank_password_is_refused_before_any_submit_attempt():
    from automation.auth import _do_login
    logged = []

    class _Page:
        async def goto(self, *a, **k):
            raise AssertionError("must not reach the portal with no password")

    try:
        asyncio.run(_do_login(_Page(), "ABCD12345E", "ABCXXXXXXX", "",
                              logged.append))
    except RuntimeError as e:
        assert "no password is stored" in str(e)
    else:
        raise AssertionError("a blank password should fail fast")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("PASS")
