"""MediReport settings."""
import os

DB_PATH = os.environ.get("MEDIREPORT_DB", "medireport.db")
CACHE_TTL_SECONDS = int(os.environ.get("MEDIREPORT_CACHE_TTL", "600"))
CLINIC_NAME = "CityCare Diagnostics"
