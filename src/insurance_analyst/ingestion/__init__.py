"""Data ingestion layer for loading insurance company financial data."""

from insurance_analyst.ingestion.base import DataSource
from insurance_analyst.ingestion.csv_loader import CSVLoader
from insurance_analyst.ingestion.sample_data import SampleDataGenerator

__all__ = ["DataSource", "CSVLoader", "SampleDataGenerator"]
