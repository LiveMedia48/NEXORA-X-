"""Environment-based configuration; never store credentials in source code."""
import json

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "NEXORA-X"
    app_env: str = "development"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_access_token: str | None = Field(default=None, min_length=32)
    database_path: str = "data/nexora.db"
    database_encryption_key: SecretStr | None = Field(default=None, validation_alias="DATABASE_ENCRYPTION_KEY")
    mqtt_password: SecretStr | None = Field(default=None, validation_alias="MQTT_PASSWORD")
    device_api_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_DEVICE_API_TOKEN")
    otel_exporter_otlp_endpoint: str | None = Field(default=None, validation_alias="OTEL_EXPORTER_OTLP_ENDPOINT")
    otel_exporter_otlp_headers: SecretStr | None = Field(default=None, validation_alias="OTEL_EXPORTER_OTLP_HEADERS")
    otel_service_name: str = Field(default="nexora-x", validation_alias="OTEL_SERVICE_NAME")
    otel_export_timeout_seconds: float = Field(default=5.0, ge=1.0, le=30.0, validation_alias="OTEL_EXPORT_TIMEOUT_SECONDS")
    otel_metric_export_interval_seconds: float = Field(default=30.0, ge=5.0, le=300.0, validation_alias="OTEL_METRIC_EXPORT_INTERVAL_SECONDS")
    api_rate_limit_per_minute: int = Field(default=120, ge=10, le=10000)
    ai_model_promotion_min_pass_rate: float = Field(default=0.9, ge=0.5, le=1.0)
    ai_model_drift_drop_threshold: float = Field(default=0.1, ge=0.01, le=0.5)
    redis_url: str | None = None
    postgres_queue_url: SecretStr | None = Field(default=None, validation_alias="POSTGRES_QUEUE_URL")
    vault_addr: str | None = Field(default=None, validation_alias="VAULT_ADDR")
    vault_token: SecretStr | None = Field(default=None, validation_alias="VAULT_TOKEN")
    vault_namespace: str | None = Field(default=None, validation_alias="VAULT_NAMESPACE")
    vault_kv_mount: str = Field(default="secret", validation_alias="VAULT_KV_MOUNT")
    vault_kv_path: str = Field(default="nexora/production", validation_alias="VAULT_KV_PATH")
    vault_kv_version: int = Field(default=2, validation_alias="VAULT_KV_VERSION")
    vault_timeout_seconds: float = Field(default=5.0, ge=1.0, le=30.0, validation_alias="VAULT_TIMEOUT_SECONDS")
    session_ttl_hours: int = Field(default=12, ge=1, le=720)
    trusted_proxy_ips: list[str] = Field(default_factory=list)
    zero_trust_enforce_mtls: bool = Field(default=False, validation_alias="NEXORA_ZERO_TRUST_ENFORCE_MTLS")
    zero_trust_database_path: str | None = Field(default=None, validation_alias="NEXORA_ZERO_TRUST_DATABASE_PATH")
    mtls_proxy_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_MTLS_PROXY_TOKEN")
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    google_ai_api_key: SecretStr | None = None
    ai_provider_order: list[str] = Field(default_factory=lambda: ["openai", "anthropic", "gemini", "ollama", "openai-compatible"])
    mfa_encryption_key: SecretStr | None = None
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    app_public_url: str = "http://127.0.0.1:8000"
    require_email_verification: bool = False
    session_secret: SecretStr | None = None
    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: SecretStr | None = None
    oidc_redirect_uri: str | None = None
    oidc_default_workspace_id: str = "default"
    scim_token: SecretStr | None = None
    scim_workspace_id: str = "default"
    scim_role_mapping: str = "{}"
    anthropic_model: str = "claude-haiku-4-5"
    google_ai_model: str = "gemini-2.5-flash"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"


    # Outbound technology gateway settings are read from the same .env file
    # as the rest of the application. Tokens remain SecretStr values.
    bridge_robotics_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_ROBOTICS_URL")
    bridge_robotics_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_ROBOTICS_TOKEN")
    bridge_quantum_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_QUANTUM_URL")
    bridge_quantum_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_QUANTUM_TOKEN")
    bridge_bci_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_BCI_URL")
    bridge_bci_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_BCI_TOKEN")
    bridge_xr_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_XR_URL")
    bridge_xr_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_XR_TOKEN")
    bridge_iot_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_IOT_URL")
    bridge_iot_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_IOT_TOKEN")
    bridge_lab_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_LAB_URL")
    bridge_lab_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_LAB_TOKEN")
    bridge_space_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_SPACE_URL")
    bridge_space_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_SPACE_TOKEN")
    bridge_siem_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_SIEM_URL")
    bridge_siem_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_SIEM_TOKEN")
    bridge_cybersecurity_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_CYBERSECURITY_URL")
    bridge_cybersecurity_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_CYBERSECURITY_TOKEN")
    bridge_biotech_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_BIOTECH_URL")
    bridge_biotech_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_BIOTECH_TOKEN")
    bridge_materials_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_MATERIALS_URL")
    bridge_materials_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_MATERIALS_TOKEN")
    bridge_energy_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_ENERGY_URL")
    bridge_energy_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_ENERGY_TOKEN")
    bridge_digital_twins_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_DIGITAL_TWINS_URL")
    bridge_digital_twins_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_DIGITAL_TWINS_TOKEN")
    bridge_advanced_computing_url: str | None = Field(default=None, validation_alias="NEXORA_BRIDGE_ADVANCED_COMPUTING_URL")
    bridge_advanced_computing_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_BRIDGE_ADVANCED_COMPUTING_TOKEN")
    reference_gateway_token: SecretStr | None = Field(default=None, validation_alias="NEXORA_REFERENCE_GATEWAY_TOKEN")
    reference_gateway_host: str = Field(default="127.0.0.1", validation_alias="NEXORA_REFERENCE_GATEWAY_HOST")
    reference_gateway_port: int = Field(default=9000, ge=1, le=65535, validation_alias="NEXORA_REFERENCE_GATEWAY_PORT")
    bridge_http_allowlist: list[str] = Field(default_factory=list, validation_alias="NEXORA_BRIDGE_HTTP_ALLOWLIST")
    hardware_devices_json: str = Field(default="[]", validation_alias="NEXORA_HARDWARE_DEVICES")
    saml_idp_entity_id: str | None = Field(default=None, validation_alias="SAML_IDP_ENTITY_ID")
    saml_idp_sso_url: str | None = Field(default=None, validation_alias="SAML_IDP_SSO_URL")
    saml_idp_slo_url: str | None = Field(default=None, validation_alias="SAML_IDP_SLO_URL")
    saml_idp_x509_cert: str | None = Field(default=None, validation_alias="SAML_IDP_X509_CERT")
    saml_sp_entity_id: str | None = Field(default=None, validation_alias="SAML_SP_ENTITY_ID")
    saml_acs_url: str | None = Field(default=None, validation_alias="SAML_ACS_URL")
    saml_slo_url: str | None = Field(default=None, validation_alias="SAML_SLO_URL")
    saml_sp_x509_cert: str | None = Field(default=None, validation_alias="SAML_SP_X509_CERT")
    saml_sp_private_key: str | None = Field(default=None, validation_alias="SAML_SP_PRIVATE_KEY")
    saml_email_attribute: str = Field(default="email", validation_alias="SAML_EMAIL_ATTRIBUTE")
    saml_email_verified_attribute: str = Field(default="", validation_alias="SAML_EMAIL_VERIFIED_ATTRIBUTE")
    saml_mfa_attribute: str = Field(default="", validation_alias="SAML_MFA_ATTRIBUTE")
    saml_trust_idp_email_verification: bool = Field(default=False, validation_alias="SAML_TRUST_IDP_EMAIL_VERIFICATION")
    saml_default_workspace_id: str = Field(default="default", validation_alias="SAML_DEFAULT_WORKSPACE_ID")

    def scim_role_mapping_data(self) -> dict[str, str]:
        raw = self.scim_role_mapping.strip()
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("SCIM_ROLE_MAPPING must be a JSON object") from exc
        if not isinstance(parsed, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in parsed.items()
        ):
            raise RuntimeError("SCIM_ROLE_MAPPING must map group names to role strings")
        return parsed

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
        secrets_dir="/run/secrets",
    )


settings = Settings()
