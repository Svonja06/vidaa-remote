"""Control a Hisense VIDAA TV over the local MQTT interface."""

from importlib.metadata import PackageNotFoundError, version

from vidaa.client import VidaaTV
from vidaa.config import VidaaConfig
from vidaa.errors import AuthError, ConfigError, NotPairedError, TvTimeout, VidaaError
from vidaa.models import App, DeviceInfo, Source, TvState, VolumeStatus

try:
    __version__ = version("vidaa-remote")
except PackageNotFoundError:
    __version__ = "0.1.0"

__all__ = [
    "App",
    "AuthError",
    "ConfigError",
    "DeviceInfo",
    "NotPairedError",
    "Source",
    "TvState",
    "TvTimeout",
    "VidaaConfig",
    "VidaaError",
    "VidaaTV",
    "VolumeStatus",
    "__version__",
]
