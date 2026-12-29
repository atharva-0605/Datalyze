import os
import smtplib
import ssl
import sys
from unittest.mock import MagicMock, patch

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings
from app.services.email_service import (
    SmtpDeliveryError,
    build_workspace_digest_content,
    send_smtp_email,
    test_smtp_connection as run_smtp_test,
)


def _mock_smtp_server(auth_feature: str = "LOGIN PLAIN", has_starttls: bool = True):
    srv = MagicMock()
    srv.esmtp_features = {"auth": auth_feature}
    srv.has_extn.side_effect = lambda name: name.lower() == "starttls" and has_starttls
    srv.auth.return_value = (235, b"2.7.0 Accepted")
    return srv


def test_port_465_uses_smtp_ssl_with_verified_context_and_auth_plain(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 465)
    monkeypatch.setattr(settings, "SMTP_USER", "sender@example.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "dummyapppassword")
    monkeypatch.setattr(settings, "SMTP_FROM", "sender@example.com")

    srv = _mock_smtp_server(auth_feature="LOGIN PLAIN")
    with patch("app.services.email_service.smtplib.SMTP_SSL", return_value=srv) as mock_ssl, \
         patch("app.services.email_service.smtplib.SMTP") as mock_plain:
        res = run_smtp_test()

    assert res["ok"] is True
    assert res["state"] == "authenticated"
    mock_ssl.assert_called_once()
    mock_plain.assert_not_called()
    ctx = mock_ssl.call_args.kwargs["context"]
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    srv.auth.assert_called_once()
    assert srv.auth.call_args.args[0] == "PLAIN"
    srv.login.assert_not_called()
    srv.quit.assert_called_once()


def test_port_587_uses_starttls_and_refuses_plaintext(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USER", "sender@example.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "dummyapppassword")
    monkeypatch.setattr(settings, "SMTP_FROM", "sender@example.com")

    srv = _mock_smtp_server(auth_feature="LOGIN PLAIN", has_starttls=True)
    with patch("app.services.email_service.smtplib.SMTP", return_value=srv) as mock_smtp, \
         patch("app.services.email_service.smtplib.SMTP_SSL") as mock_ssl:
        res = run_smtp_test()

    assert res["ok"] is True
    assert res["state"] == "authenticated"
    mock_smtp.assert_called_once()
    mock_ssl.assert_not_called()
    srv.starttls.assert_called_once()
    assert srv.starttls.call_args.kwargs["context"].verify_mode == ssl.CERT_REQUIRED
    srv.auth.assert_called_once()

    # Refuse plaintext authentication on port 587 if STARTTLS is absent
    srv_no_tls = _mock_smtp_server(auth_feature="LOGIN PLAIN", has_starttls=False)
    with patch("app.services.email_service.smtplib.SMTP", return_value=srv_no_tls):
        bad = run_smtp_test()
    assert bad["ok"] is False
    assert bad["state"] == "failed"
    assert "STARTTLS" in bad["detail"]
    srv_no_tls.auth.assert_not_called()
    srv_no_tls.login.assert_not_called()


def test_smtp_auth_failed_and_disconnected_states(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 465)
    monkeypatch.setattr(settings, "SMTP_USER", "sender@example.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "badsecretpassword")
    monkeypatch.setattr(settings, "SMTP_FROM", "sender@example.com")

    # 535 auth error -> state="auth_failed", no credential leak
    srv_auth = _mock_smtp_server(auth_feature="LOGIN PLAIN")
    srv_auth.auth.side_effect = smtplib.SMTPAuthenticationError(535, b"5.7.8 BadCredentials")
    with patch("app.services.email_service.smtplib.SMTP_SSL", return_value=srv_auth):
        res = run_smtp_test()
    assert res["ok"] is False
    assert res["state"] == "auth_failed"
    assert "badsecretpassword" not in res["detail"]

    # Disconnect -> state="disconnected"
    srv_disc = _mock_smtp_server(auth_feature="LOGIN PLAIN")
    srv_disc.auth.side_effect = smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
    with patch("app.services.email_service.smtplib.SMTP_SSL", return_value=srv_disc):
        res2 = run_smtp_test()
    assert res2["ok"] is False
    assert res2["state"] == "disconnected"

    # send_smtp_email raises typed SmtpDeliveryError with state
    with patch("app.services.email_service.smtplib.SMTP_SSL", return_value=srv_auth):
        with pytest.raises(SmtpDeliveryError) as exc:
            send_smtp_email("dest@example.com", "Subj", "Text", "<p>Text</p>")
    assert exc.value.state == "auth_failed"
    assert "badsecretpassword" not in str(exc.value)


def test_digest_content_uses_genuine_workspace_stats():
    subj, text_body, html_body, digest_hash = build_workspace_digest_content(
        workspace_name="Plant Analytics",
        datasets=[{"filename": "cleaned.xlsx", "version": "Cleaned", "row_count": 120, "health_score": 100.0}],
        insights=[{"source_type": "DATASET_SUMMARY", "narrative_text": "Energy_kWh total 28,203.71 across 120 rows."}],
        frequency="Weekly",
    )
    assert "Plant Analytics" in subj
    assert "cleaned.xlsx" in text_body and "120 rows" in text_body
    assert "28,203.71" in html_body
    assert len(digest_hash) == 64
