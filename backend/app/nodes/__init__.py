"""Built-in node catalogue. Importing this package registers every node."""

from app.nodes import (  # noqa: F401
    discover_template,
    extract,
    generate,
    human_review,
    ingest,
    persist,
    semantic_mapping,
    validate,
)
