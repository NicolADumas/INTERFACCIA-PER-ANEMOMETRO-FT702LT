"""Shared pytest Qt hygiene fixture for offscreen PySide6 regression runs."""

from __future__ import annotations

import gc
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _qt_deferred_cleanup() -> None:
    yield
    try:
        from PySide6.QtCore import QCoreApplication, QEvent
    except Exception:
        return
    app = QCoreApplication.instance()
    if app is not None:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, int(QEvent.Type.DeferredDelete))
        app.processEvents()
    gc.collect()
