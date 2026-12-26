"""
PDFium (pypdfium2) is not thread-safe, and its callers run in worker threads: hold
PDFIUM_LOCK from opening a document until its pages, bitmaps and the document are closed.
"""

import threading

PDFIUM_LOCK = threading.Lock()
