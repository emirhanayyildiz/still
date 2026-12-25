# Contributing

Thanks for your interest in contributing to still! Small, focused pull requests are easiest to review.

## Getting started

The project has three parts. Follow the setup instructions for the part you want to work on:

- **Laptop collector and CLI:** start with the [main README](README.md) for prerequisites, environment setup and development commands.
- **Android phone app:** see [app/README.md](app/README.md) for Flutter, Android SDK and JDK requirements, build steps and app setup.
- **Encrypted relay:** see [relay/README.md](relay/README.md) for local development and Cloudflare Worker deployment.

You do not need to set up every part to work on one area.

## Run the tests

Run the relevant checks from the repository root unless a command says otherwise:

| Area | Commands |
| --- | --- |
| Laptop | `uv run pytest -q` |
| Phone app | `cd app && flutter test && flutter analyze` |
| Relay | `cd relay && npm test` |

If your change crosses multiple areas, run the checks for each affected area. In your pull request, mention which commands you ran and whether they passed.

## Pull requests

- Keep each pull request small and focused on one change.
- Explain the problem and the intended fix.
- Include or update tests when behavior changes.
- Do not commit real usage data, secrets, API keys, relay enroll keys, or phone pairing codes. Use dummy data in examples and tests.
- Before submitting, review the diff to make sure no private data or generated files were included.

Thanks for helping improve still!
