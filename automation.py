"""Command-line launcher for Gemini and WordPress jobs."""
if __name__ == "__main__":
    from runpy import run_module
    run_module("auto_upload.automation", run_name="__main__", alter_sys=True)
