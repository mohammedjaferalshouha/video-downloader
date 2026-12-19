"""Application configuration API, kept as a stable import boundary."""

from configuration import load_configuration, save_configuration

__all__ = ["load_configuration", "save_configuration"]
