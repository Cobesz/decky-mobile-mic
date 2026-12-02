# Security policy

## Report a vulnerability

Do not post vulnerability details, proof-of-concept material, or sensitive logs in public issues or pull requests.

On GitHub, open this repository’s **Security and quality** tab and choose **Report a vulnerability** if the button is available. If it is not available, open a public issue asking for a private reporting channel. Keep that request generic: do not include the affected component, symptoms, or any technical details. Wait for a private channel before sharing the report.

In the private report, include the affected plugin version or commit, connection mode (Wi-Fi or Web), OS and Decky Loader versions, a short description of the impact, and enough information for maintainers to assess the issue. Redact credentials, IP addresses, device names, QR codes, and personal data. Do not send audio recordings.

## Scope and known limitations

Report concerns involving the wrapper, its packaging, or how it starts and configures the bundled MicYou CLI. If you are unsure whether the problem originates in Decky Mobile Mic or upstream MicYou, say so in the private report.

Native Wi-Fi mode uses MicYou’s LAN service; this wrapper adds no authentication or encryption to it. Use it only on a trusted local network. Do not expose it to the internet or forward its port. Use the public bug form for ordinary connection and audio troubleshooting, not for suspected vulnerabilities.
