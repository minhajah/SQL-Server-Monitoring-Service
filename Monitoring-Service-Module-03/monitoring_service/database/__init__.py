"""Explicit, short-lived SQL Server connectivity checks."""
from .connection import ConnectionCheckError, check_repository

__all__ = ['ConnectionCheckError', 'check_repository']
