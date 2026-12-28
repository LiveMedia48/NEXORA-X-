import pytest

from nexora.security.identity import IdentityStore


def test_oidc_cannot_link_an_existing_account_from_another_workspace(tmp_path):
    identities = IdentityStore(str(tmp_path / "oidc-workspace.db"))
    identities.bootstrap("owner-default@example.test", "a-strong-existing-password")
    workspace = identities.create_workspace(
        "Isolated workspace", "owner-isolated@example.test",
        "a-strong-isolated-password",
    )["workspace"]["workspace_id"]

    with pytest.raises(PermissionError, match="another workspace"):
        identities.login_oidc(
            "https://idp.example.test", "cross-tenant-subject",
            "owner-default@example.test", True, workspace_id=workspace,
        )


def test_oidc_identity_cannot_be_replayed_into_another_workspace(tmp_path):
    identities = IdentityStore(str(tmp_path / "oidc-replay.db"))
    identities.bootstrap("default-owner@example.test", "a-strong-existing-password")
    workspace = identities.create_workspace(
        "Isolated workspace", "isolated-owner@example.test",
        "a-strong-isolated-password",
    )["workspace"]["workspace_id"]

    linked = identities.login_oidc(
        "https://idp.example.test", "stable-subject",
        "isolated-owner@example.test", True, workspace_id=workspace,
    )
    assert linked["user"]["workspace_id"] == workspace

    with pytest.raises(PermissionError, match="not linked to this workspace"):
        identities.login_oidc(
            "https://idp.example.test", "stable-subject",
            "isolated-owner@example.test", True, workspace_id="default",
        )


@pytest.mark.parametrize("issuer", [
    "http://idp.example.test",
    "https://user:pass@idp.example.test",
    "https://idp.example.test?tenant=other",
    "https://idp.example.test#fragment",
])
def test_oidc_rejects_noncanonical_or_insecure_issuer_urls(tmp_path, issuer):
    identities = IdentityStore(str(tmp_path / "oidc-issuer.db"))
    identities.bootstrap("owner@example.test", "a-strong-existing-password")
    with pytest.raises(ValueError, match="OIDC issuer"):
        identities.login_oidc(
            issuer, "issuer-subject", "owner@example.test", True,
        )
