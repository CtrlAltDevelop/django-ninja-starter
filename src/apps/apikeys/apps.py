from django.apps import AppConfig

from infrastructure.common.appsettings import AppSettings, Requirement


class ApiKeysConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.apikeys"
    label = "apikeys"
    verbose_name = "API keys"

    settings_spec = AppSettings(
        title="API keys",
        summary="Scoped, expiring keys for scripts and services, stored only as hashes.",
        requirements=(
            Requirement(
                "APIKEYS_ENABLED",
                env="DJANGO_APIKEYS_ENABLED",
                purpose="whether this deployment issues API keys at all",
                required=True,
            ),
            Requirement(
                "API_KEY_SCOPES",
                env="DJANGO_API_KEY_SCOPES",
                purpose="the scopes a key may be given; none can be created while empty",
            ),
        ),
    )
