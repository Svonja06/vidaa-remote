"""Errors raised by the VIDAA client and CLI."""


class VidaaError(Exception):
    """Base error for configuration, pairing, and TV commands."""


class ConfigError(VidaaError):
    """The configuration or token file cannot be used."""


class AuthError(VidaaError):
    """The TV rejected pairing or the MQTT login."""


class NotPairedError(AuthError):
    """There is no usable pairing for this TV."""


class TvTimeout(VidaaError):
    """The TV did not answer in time."""
