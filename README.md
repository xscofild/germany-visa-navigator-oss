# Germany Visa Navigator

Local prototype for exploring German visa routes and seeing why a route needs manual review. This tool is not an immigration decision or legal advice. Check the current rule and its source before acting. An unreadable or uncertain document is not a verified qualification.

## Local evaluation only

Use Python 3.12 and the hashed requirements.lock, which was prepared for Windows. Install only into a fresh environment using trusted package sources or a separately verified wheel directory. No model weights, real documents, fonts or credentials are bundled in this source directory.

From the source root, with the isolated environment active:

```powershell
python -m pip install --require-hashes -r requirements.lock
# Enter a unique local password, at least 24 characters. Do not reuse a real account password.
$secret = Read-Host 'Local QA password' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
try {
    $env:VISA_V2_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    python -m uvicorn visa_v2.app:create_app --factory --host 127.0.0.1 --port 8013
} finally {
    Remove-Item -LiteralPath Env:VISA_V2_PASSWORD -ErrorAction SilentlyContinue
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    $secret.Dispose()
}
```

If port 8013 is occupied, pick another free loopback port. Do not bind to a public interface. Use synthetic profiles and documents only. Local OCR and model integration require separately configured dependencies and are not necessary for the rules-only test. To run it: `python -B -m unittest -q test_rules_v2`.

## Status

Public source release for local evaluation with synthetic documents only. No public deployment is provided. See THIRD_PARTY_NOTICES.md for dependencies. Project-owned source is licensed under GNU AGPL version 3 only (SPDX: AGPL-3.0-only); see LICENSE. Third-party components retain their own terms; see THIRD_PARTY_NOTICES.md. For any covered modified version offered over a network, give its users a prominent, free link to the corresponding source of that version.
## Continuous integration

The public workflow runs tests for route rules, evidence handling, local authentication and PDF export using synthetic data. Live OCR and model UAT are separate local checks and are not represented by the public CI status.
