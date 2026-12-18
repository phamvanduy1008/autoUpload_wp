"""PyInstaller entry point for the UI and the isolated PDF worker."""
import multiprocessing
import sys


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if sys.argv[1:2] == ["--pdf-worker"]:
        del sys.argv[1]
        from auto_upload.pdf.engine import main
    elif sys.argv[1:2] == ["--self-check"]:
        import os
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from PySide6.QtWidgets import QApplication
        from auto_upload.ui.theme import apply_theme
        from auto_upload.content.gemini_content import PROMPT_FILE
        from auto_upload.pdf.engine import pdf
        from auto_upload.credentials import move_credentials
        app = QApplication([])
        apply_theme(app,"light")
        assert app.property("lexendLoaded") and PROMPT_FILE.is_file() and pdf.VersionBind
        print("Catalogue Studio ready")
        sys.exit(0)
    else:
        from auto_upload.ui.catalogue_app import main
    main()
