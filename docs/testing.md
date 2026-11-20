# Testing

Backend tests are in `backend\tests\test_api.py` and cover seeded data, invalid menu items, cancellation confirmation/idempotency, multilingual command parsing, the Ready → Collected lifecycle, and role guards. `frontend\scripts\eval-runner.cjs` runs the same backend evaluation command so `npm run test:evals` remains the single hackathon check.

Run:

```powershell
$env:PYTHONPATH = "backend"
python -m pytest backend\tests -q
```

The parser accepts English, common Hindi and Telugu food aliases. Recognition quality for accents and mixed-language speech depends on the configured browser or cloud speech provider; the deterministic fallback only promises the documented examples and aliases.

Browser microphone and Porcupine hardware paths are intentionally kept separate from deterministic tests. Use a real active browser tab with microphone permission to validate wake-word/audio capture, and configure `TRANSCRIPTION_PROVIDER` plus an API key to validate cloud transcription. Tests never claim to prove microphone hardware or third-party provider availability.
