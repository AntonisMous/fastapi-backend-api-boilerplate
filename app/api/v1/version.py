# app/api/v1/version.py
"""
Version 1 API information.

This module contains metadata and documentation for version 1 of the API.
"""
from app.core.settings_factory import get_settings

settings = get_settings()

# API version information
API_VERSION_INFO = {
    "version": settings.app_version,
    "title": settings.app_name,
    "description": f"Version {settings.app_version} of the {settings.app_name}",
}

# API documentation
API_DESCRIPTION = f"""
## Description

This is version {settings.app_version} of the {settings.app_name}.

## Features

* User Authentication

## Breaking Changes

When breaking changes are necessary, a new API version will be released.
"""
