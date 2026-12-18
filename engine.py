"""Compatibility launcher for PDF extraction and Windows subprocesses."""
if __name__ == "__main__":
    from runpy import run_module
    run_module("auto_upload.pdf.engine", run_name="__main__", alter_sys=True)
