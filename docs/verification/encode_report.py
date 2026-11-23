#!/usr/bin/env python
"""Encode the verification report as base64 for attachment."""

import base64
import sys

# Read the report file
with open("docs/verification/2026-11-23_st2_design_security.md", "r") as f:
    content = f.read()

# Encode as base64
encoded = base64.b64encode(content.encode('utf-8')).decode('ascii')

# Print the encoded content
print(encoded)
