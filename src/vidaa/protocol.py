"""Topic paths and other fixed shapes of the VIDAA MQTT broker.

Credential material that the broker expects lives in :mod:`vidaa.credentials`.
This module is only the path layout.
"""

from __future__ import annotations

MQTT_PORT = 36669
WOL_PORT = 9
WOL_BROADCAST = "255.255.255.255"

BROADCAST_STATE = "/remoteapp/mobile/broadcast/ui_service/state"
BROADCAST_VOLUME = "/remoteapp/mobile/broadcast/platform_service/actions/volumechange"

CONNECT_PAYLOAD = {"app_version": 2, "connect_result": 0, "device_type": "Mobile App"}


def tv_action(service: str, client_id: str, action: str) -> str:
    """Topic the remote publishes to ask the TV to do something."""
    return f"/remoteapp/tv/{service}/{client_id}/actions/{action}"


def tv_data(service: str, client_id: str, name: str) -> str:
    """Topic the remote publishes for a data request such as token refresh."""
    return f"/remoteapp/tv/{service}/{client_id}/data/{name}"


def mobile_data(service: str, client_id: str, name: str) -> str:
    """Topic the TV uses to answer one paired client."""
    return f"/remoteapp/mobile/{client_id}/{service}/data/{name}"


def session_topics(client_id: str) -> tuple[str, ...]:
    """Specific topics for one session.

    Older firmware refused wildcard subscriptions, so the client names every
    topic it needs. Newer firmware may allow wildcards; specific names still work.
    """
    return (
        BROADCAST_STATE,
        BROADCAST_VOLUME,
        mobile_data("ui_service", client_id, "state"),
        mobile_data("ui_service", client_id, "gettvstate"),
        mobile_data("ui_service", client_id, "sourcelist"),
        mobile_data("ui_service", client_id, "applist"),
        mobile_data("ui_service", client_id, "authentication"),
        mobile_data("ui_service", client_id, "authenticationcode"),
        mobile_data("ui_service", client_id, "vidaa_app_connect"),
        mobile_data("ui_service", client_id, "tokenissuance"),
        mobile_data("platform_service", client_id, "tokenissuance"),
        mobile_data("platform_service", client_id, "volume"),
        mobile_data("platform_service", client_id, "getvolume"),
        mobile_data("platform_service", client_id, "gettvinfo"),
        mobile_data("platform_service", client_id, "getdeviceinfo"),
        mobile_data("platform_service", client_id, "tvinfo"),
    )


def token_refresh_topics(client_id: str) -> tuple[str, str]:
    """Publish targets for a refresh, in the order they should be tried.

    Public captures disagree on ``data/gettoken`` versus ``actions/gettoken``.
    The data path is the one independent write-ups agree on, so it goes first.
    """
    return (
        tv_data("platform_service", client_id, "gettoken"),
        tv_action("platform_service", client_id, "gettoken"),
    )


def is_pin_prompt(topic: str) -> bool:
    """True for the empty message that means the PIN dialog is on screen."""
    return topic.rstrip("/").endswith("/ui_service/data/authentication")


def is_state_topic(topic: str) -> bool:
    return (
        topic.endswith("/ui_service/state")
        or topic.endswith("/ui_service/data/state")
        or (topic.endswith("/data/gettvstate"))
    )


def is_volume_topic(topic: str) -> bool:
    return (
        topic.endswith("/volumechange")
        or topic.endswith("/data/volume")
        or topic.endswith("/data/getvolume")
    )


def is_token_topic(topic: str) -> bool:
    return topic.endswith("/tokenissuance")


def is_info_topic(topic: str) -> bool:
    return topic.endswith(("/gettvinfo", "/getdeviceinfo", "/data/tvinfo"))
