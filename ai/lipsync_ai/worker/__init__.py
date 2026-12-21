"""GPU worker: pulls jobs from the backend, runs a model adapter, uploads the result.

The same code runs on Colab, a GPU server, or (with the mock adapter) a laptop.
"""
