"""Check the configured product knowledge binding offline. No copying or writes."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from app import platform_content, product_knowledge
from app.config import settings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tenant_id', help="Expected business UUID from the target database")
    args = parser.parse_args(argv)
    if not product_knowledge.enabled(args.tenant_id):
        parser.error("Expected UUID must match a valid PRODUCT_KNOWLEDGE_TENANT_ID")
    print(json.dumps({
        "mode": "read-only",
        "profile": "launch" if settings.launch_schema else "full",
        "articles": len(platform_content.articles()),
        "excluded_ids": len(product_knowledge.retired_ids(args.tenant_id)),
    }))


if __name__ == '__main__':
    main()
