"""Convenience entrypoint to load CSVs into SQLite database."""

from insightflow.load_data import load_all_csvs, print_database_summary

if __name__ == "__main__":
    print("Ingesting Olist Brazilian E-Commerce dataset into insightflow.db...")
    load_all_csvs()
    print_database_summary()
