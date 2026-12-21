"""Requirement document upload security, download, checksum, and RBAC tests."""

import io


def test_document_upload_security_download_and_delete(client, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, c1_headers = auth_factory("c1@acme.io", "client")
    _, c2_headers = auth_factory("c2@other.io", "client")

    req_resp = client.post(
        "/api/v1/requirements",
        json={
            "title": "Architecture Spec Intake",
            "overview": "Upload architecture specification PDF and requirements markdown.",
        },
        headers=c1_headers,
    )
    rfp_code = req_resp.get_json()["data"]["requirement"]["code"]

    # Reject disallowed extension (.sh)
    bad_ext = client.post(
        f"/api/v1/requirements/{rfp_code}/documents",
        data={"file": (io.BytesIO(b"#!/bin/sh\nrm -rf /"), "exploit.sh")},
        content_type="multipart/form-data",
        headers=c1_headers,
    )
    assert bad_ext.status_code == 422

    # Reject spoofed PDF magic bytes
    spoof_pdf = client.post(
        f"/api/v1/requirements/{rfp_code}/documents",
        data={"file": (io.BytesIO(b"MZ_NOT_REALLY_PDF"), "fake.pdf")},
        content_type="multipart/form-data",
        headers=c1_headers,
    )
    assert spoof_pdf.status_code == 422

    # Valid PDF upload succeeds
    valid_pdf = client.post(
        f"/api/v1/requirements/{rfp_code}/documents",
        data={"file": (io.BytesIO(b"%PDF-1.7\n%WareSoft test spec\n"), "../../spec_v1.pdf")},
        content_type="multipart/form-data",
        headers=c1_headers,
    )
    assert valid_pdf.status_code == 201
    doc = valid_pdf.get_json()["data"]["document"]
    assert doc["original_filename"] == "spec_v1.pdf"
    assert len(doc["sha256_checksum"]) == 64

    # Another client cannot list or download this document
    assert client.get(f"/api/v1/requirements/{rfp_code}/documents", headers=c2_headers).status_code == 403
    assert client.get(f"/api/v1/documents/{doc['id']}/download", headers=c2_headers).status_code == 403

    # Owner downloads cleanly with nosniff header
    dl = client.get(f"/api/v1/documents/{doc['id']}/download", headers=c1_headers)
    assert dl.status_code == 200
    assert dl.headers.get("X-Content-Type-Options") == "nosniff"
    assert dl.data.startswith(b"%PDF-1.7")
    dl.close()

    # Client lacks delete permission; PM can delete
    assert client.delete(f"/api/v1/documents/{doc['id']}", headers=c1_headers).status_code == 403
    assert client.delete(f"/api/v1/documents/{doc['id']}", headers=pm_headers).status_code == 200
    assert client.get(f"/api/v1/documents/{doc['id']}/download", headers=pm_headers).status_code == 404
