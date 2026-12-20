"""Recognizer registry. To add a provider: implement Recognizer, add a factory here."""
from __future__ import annotations

from ..config import Settings
from .base import Recognizer, RecognitionError
from .mock import MockRecognizer


def build_recognizer(settings: Settings) -> Recognizer:
    name = settings.recognizer
    if name == "mock":
        return MockRecognizer()
    if name == "audd":
        from .audd import AuddRecognizer
        return AuddRecognizer(settings.audd_api_token)  # empty -> AudD public test token
    if name == "acrcloud":
        from .acrcloud import AcrCloudRecognizer
        return AcrCloudRecognizer(settings.acr_host, settings.acr_access_key, settings.acr_access_secret)
    raise ValueError(f"Unknown FLSONGS_RECOGNIZER '{name}' (use mock, audd or acrcloud)")


__all__ = ["Recognizer", "RecognitionError", "build_recognizer"]
