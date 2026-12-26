# SPDX-License-Identifier: GPL-3.0-or-later
"""GitHub's certificate and the expired copies Windows keeps. On 26 December
2026 GitHub changed to another issuer, and the update check failed on every PC
whose store held an old copy of that issuer's certificate."""
import base64
import logging
import ssl
import sys
import types

import pytest

from gui_v2 import updater as U

SERVER = ssl.Purpose.SERVER_AUTH.oid
# Made for this test: "Old copy" ended in 2021, "Good root" lasts until 2120.
OLD = base64.b64decode(
    "MIIBezCCASGgAwIBAgIUHX2lwm3jXVrDT3JrfumUorU4WhgwCgYIKoZIzj0EAwIwEzERMA8GA1UE"
    "AwwIT2xkIGNvcHkwHhcNMjAwMTAxMDAwMDAwWhcNMjEwMTAxMDAwMDAwWjATMREwDwYDVQQDDAhP"
    "bGQgY29weTBZMBMGByqGSM49AgEGCCqGSM49AwEHA0IABCUBi7Sb0iIJ3oY4hiUwpa/D8o3hJm/b"
    "Zoi0+270J3GWSanfniynssXWwK+o0nIRz55xRTdvt4kujx7a5uOHDFSjUzBRMB0GA1UdDgQWBBQI"
    "eyJUG3ASTFLIF74cuX4BtjYf+DAfBgNVHSMEGDAWgBQIeyJUG3ASTFLIF74cuX4BtjYf+DAPBgNV"
    "HRMBAf8EBTADAQH/MAoGCCqGSM49BAMCA0gAMEUCIQD6BxgmBFObnubb3LepimXDpDwWs8ojbAgr"
    "Osfc2I31VgIgCBJwBiFMhDCHIAMKF/HaBR/nv29aS5CkYWVE6YRPDZo=")
GOOD = base64.b64decode(
    "MIIBfjCCASWgAwIBAgIUCDN5aEjpJ+RIR4u0yKL77c7OgPswCgYIKoZIzj0EAwIwFDESMBAGA1UE"
    "AwwJR29vZCByb290MCAXDTIwMDEwMTAwMDAwMFoYDzIxMjAwMTAxMDAwMDAwWjAUMRIwEAYDVQQD"
    "DAlHb29kIHJvb3QwWTATBgcqhkjOPQIBBggqhkjOPQMBBwNCAAQyql59xFzRZg3G8yePO63eF4UI"
    "ewtZow+Y9t1+AHEIkwdL5J7RjqNnRuyClXvMWNljvIg3H7UG8IB0HKkkHfuOo1MwUTAdBgNVHQ4E"
    "FgQUbNXQDmg042iRF6Lp3UnqxmTSvjcwHwYDVR0jBBgwFoAUbNXQDmg042iRF6Lp3UnqxmTSvjcw"
    "DwYDVR0TAQH/BAUwAwEB/zAKBggqhkjOPQQDAgNHADBEAiBk1cHYGi5TMI13SYZk28/fGm2xSP4w"
    "zVsTjaOKk40PjgIgeLWP4YByQmicceMSJ8R+k4YTtUtu8OW7Sr5Tbf7SgW4=")


@pytest.fixture
def store(monkeypatch):
    """Windows' certificates, and none from certifi."""
    held = {"ROOT": [], "CA": []}
    monkeypatch.setattr(ssl, "enum_certificates", lambda name: held[name])
    monkeypatch.setitem(sys.modules, "certifi", None)
    monkeypatch.setattr(ssl.SSLContext, "set_default_verify_paths", lambda self: None)
    return held


def names(context):
    return sorted(value for cert in context.get_ca_certs()
                  for part in cert["subject"] for key, value in part)


def test_an_expired_copy_is_left_out(store):
    store["CA"] += [(OLD, "x509_asn", True)]
    store["ROOT"] += [(OLD, "x509_asn", True), (GOOD, "x509_asn", {SERVER})]
    assert names(U._tls_context()) == ["Good root"]


def test_only_what_windows_trusts_for_a_server_counts(store):
    store["ROOT"] += [(GOOD, "x509_asn", {"1.3.6.1.5.5.7.3.4"}), (GOOD, "pkcs_7_asn", True),
                      (b"no certificate", "x509_asn", True)]
    assert names(U._tls_context()) == []


def test_the_server_is_still_checked(store):
    context = U._tls_context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True


def test_certifi_covers_the_roots_windows_has_not_fetched(store, monkeypatch, tmp_path):
    book = tmp_path / "cacert.pem"
    book.write_text("# Old\n%s\n# Good\n%s" % (ssl.DER_cert_to_PEM_cert(OLD),
                                              ssl.DER_cert_to_PEM_cert(GOOD)))
    monkeypatch.setitem(sys.modules, "certifi", types.SimpleNamespace(where=lambda: str(book)))
    assert names(U._tls_context()) == ["Good root"]


def test_a_store_that_cannot_be_read_does_not_stop_it(store, monkeypatch, caplog):
    def locked(name):
        raise PermissionError(name)
    monkeypatch.setattr(ssl, "enum_certificates", locked)
    with caplog.at_level(logging.WARNING):
        assert names(U._tls_context()) == []
    assert "can't be read" in caplog.text


def test_every_connection_to_github_uses_it(monkeypatch):
    opened = []
    monkeypatch.setattr(U, "_tls_context", lambda: "checked")
    monkeypatch.setattr(U.urllib.request, "urlopen", lambda req, **more: opened.append(more))
    U._http_open("https://api.github.com/x")
    U._http_open("https://github.com/x.zip", timeout=60)
    assert opened == [{"timeout": 15, "context": "checked"}, {"timeout": 60, "context": "checked"}]
