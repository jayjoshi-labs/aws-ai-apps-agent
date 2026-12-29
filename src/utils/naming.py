"""
Turn LLM-written app names into identifiers that are safe in paths, shell scripts and AWS names.
"""

import re


def slugify(text: str) -> str:
    """Lowercase letters, digits and single hyphens only."""
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-') or 'app'


def stack_name(text: str) -> str:
    """A valid CloudFormation stack name: starts with a letter, at most 128 characters."""
    slug = slugify(text)
    if not slug[0].isalpha():
        slug = f"app-{slug}"
    return slug[:128].rstrip('-')
