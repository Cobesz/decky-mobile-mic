This update brings the frontend build and browser test dependencies up to date and fixes a diagnostic parsing issue flagged by CodeQL.

## What's changed

- Updated `@decky/api` to 1.2.0 with TypeScript 7, Rollup 5, React type definitions and related frontend packages.
- Updated the packaged browser test stack to Playwright 1.66 and React 19, with fixture support for the current Decky API and browser module format.
- Hardened native loader diagnostic parsing against exponential regex backtracking without changing runtime behavior.
- Refreshed CI action pins and Dependabot grouping for React browser test updates.

Use both **MicYou app** and **Phone browser** as before on trusted local networks. Download the plugin ZIP under **Assets** from the release, not **Source code (zip)**, and install it through **Decky Loader**.
