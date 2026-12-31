# Security policy

## Report a vulnerability

Do not put vulnerability details or proof-of-concept material in an issue or pull
request. If the repository is public and has GitHub private vulnerability reporting
enabled, use **Security and quality → Report a vulnerability**.

If that option isn't available, ask a maintainer you can already contact for a
private channel. If you must use an issue for that request, say only that you're
asking for a private security contact. Don't name the affected component, describe
symptoms, or attach anything. Wait for a private channel before sharing details.

In your private report, include the affected plugin version or commit, connection
mode if relevant, OS, Decky Loader version and the impact. Include only the details
needed to assess it. Redact credentials, IP addresses, device names and QR codes;
don't send active QR codes, client history, recordings, private keys or unsanitized
logs.

## What to report

Report issues with the plugin, its release package, download or archive extraction,
runtime verification, setup or preflight execution, audio routing, server process
lifetime, client history storage or network exposure. If you aren't sure whether
the problem is in the plugin or upstream MicYou, say so. Use the public bug form for
ordinary connection and audio problems.

MicYou doesn't authenticate phones, and audio sent through **MicYou app** is
unencrypted. Use either method only on a trusted local network and don't forward
the server's port. Test only on devices and networks you own or have permission to
use. See the [user guide](docs/user-guide.md#privacy-and-safety) for privacy limits.
