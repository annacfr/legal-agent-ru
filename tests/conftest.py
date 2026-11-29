"""Тесты всегда идут в offline-режиме: детерминированные fallback-компоненты,
без скачивания GPU-моделей и без сети. Реальные модели проверяются отдельным
запуском со снятым PRAXIS_OFFLINE.
"""

import os

os.environ.setdefault("PRAXIS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def pytest_runtest_setup(item):
    # Локальная модель включается в отдельных тестах явно через monkeypatch.
    # Даже если сервер разработки запускался с этим флагом, suite не вызывает LLM.
    os.environ.pop("PRAXIS_LOCAL_LLM", None)
