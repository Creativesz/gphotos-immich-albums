# Contributing

Bug reports, ideas and pull requests are welcome. By taking part you agree to the
[code of conduct](CODE_OF_CONDUCT.md).

## Reporting a problem

Open an [issue](https://github.com/Creativesz/gphotos-immich-albums/issues/new/choose). Log lines help a lot,
but remove album names, addresses and anything secret first. **Never post your cookies file or API key.**

Security problems go through the [security policy](SECURITY.md), not a public issue.

## Development setup

You need Python 3.13 and a current Node.js. No Google account or Immich is needed: tests and demo use fakes.

```sh
pip install -r requirements.txt httpx
python -m unittest
cd frontend && npm ci && npm run build && cd ..
python -m tests.demo      # web page with fake data, login in tests/demo.py (--setup shows the wizard)
```

## Pull requests

- Open an issue first for larger changes, so we can agree on the approach.
- Keep a pull request to one subject, and keep it small.
- Add a test when you change behaviour, and update the README when users will notice.
- Avoid new dependencies for things a few lines can do.
- The tool stays **add-only**: it must never upload or delete anything in Immich or Google Photos.
- No personal data in code, tests or screenshots.
