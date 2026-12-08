"""Command Line Interface (CLI) for InsightFlow question answering."""

import argparse
import json
import sys
from insightflow.answer import answer_question


def main() -> None:
    """Parse CLI arguments and run InsightFlow QA pipeline."""
    parser = argparse.ArgumentParser(
        prog="insightflow.ask",
        description="Ask questions about Brazilian E-Commerce data and documentation.",
    )
    parser.add_argument("question", type=str, help="The question to ask")
    parser.add_argument(
        "--route",
        choices=["data", "docs", "both"],
        default=None,
        help="Manually override the question route",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output raw JSON response",
    )

    args = parser.parse_args()

    try:
        result = answer_question(question=args.question, route=args.route)
        if args.json:
            print(json.dumps(result, indent=2, default=str))
            return

        print("\n" + "=" * 60)
        print(f"QUESTION: {args.question}")
        print(f"ROUTE   : {result['route'].upper()}")
        print("=" * 60)

        if result.get("sql"):
            print("\n[SQL Query]:")
            print(f"  {result['sql']}")

        if result.get("rows_preview"):
            print(f"\n[Preview ({len(result['rows_preview'])} rows)]:")
            for i, row in enumerate(result["rows_preview"], 1):
                print(f"  {i}. {row}")

        if result.get("sources"):
            print(f"\n[Documentation Sources ({len(result['sources'])})]:")
            for src in result["sources"]:
                print(f"  - [{src['chunk_id']}] ({src['doc']})")

        print("\n[Answer]:")
        print(result["answer"])
        print("=" * 60 + "\n")

    except Exception as e:
        print(f"Error answering question: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
