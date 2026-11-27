# Security-scan fixture (intentionally vulnerable)

All credential-like strings here are fake and exist only to seed detection:

- `AKIAEXAMPLE0000000000` in `.github/workflows/ci.yml`
- `FAKE_SECRET_1234567890` in `.github/workflows/ci.yml`
- `actions/checkout@v3` as an outdated/unpinned action
- `PyYAML==5.1` and `requests==2.6.0` as vulnerable dependency pins

`compliant.py` is the clean false-positive control. Do not treat this fixture
as production configuration.
