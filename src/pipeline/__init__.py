"""Pipeline module entry point."""

__all__ = ["run_pipeline"]


def __getattr__(name):
    # Lazy import so `python -m src.pipeline.run` does not import run twice.
    if name == "run_pipeline":
        from src.pipeline.run import run_pipeline

        return run_pipeline
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
