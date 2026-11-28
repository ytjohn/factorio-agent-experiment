def pytest_configure(config):
    config.addinivalue_line("markers", "grader: starts a headless Factorio (spatial/instance.py); skipped without one")
