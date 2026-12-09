#!/usr/bin/python
from landscape import UPSTREAM_VERSION

NAME = "Landscape Sysinfo"
DESCRIPTION = "Landscape Client"
PACKAGES = ["landscape.sysinfo"]
MODULES = []
SCRIPTS = ["scripts/landscape-sysinfo"]

# Dependencies
DEB_REQUIRES = []
REQUIRES = [f"landscape-lib={UPSTREAM_VERSION}"]
