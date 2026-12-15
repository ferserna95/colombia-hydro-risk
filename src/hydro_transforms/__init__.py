"""Spark transformations from raw files (Bronze) to clean tables (Silver).

They are plain functions DataFrame -> DataFrame, so the same code runs in the
Databricks pipeline and in local tests.
"""
