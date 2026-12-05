# Log View Web — Public Website

This directory contains the public landing and advertising website for **Log View Web**.

## Features of this Landing Page:
- **Interactive Live Log Tail Simulator:** Demonstrates WebSocket streaming, log level filtering, dynamic search, error stack trace grouping, and live buffer counters in real time.
- **Value & Efficiency Comparison:** Highlights low resource consumption (<30 MB RAM, 0 GB DB overhead) versus heavy log aggregation platforms (ELK, Loki, CloudWatch).
- **Core Architecture Showcase:** Real-time live tail, compressed `.gz`/`.tar.gz` archive streaming, tree-based filtering, custom regex parsers, and enterprise authentication (OIDC, LDAP, PBKDF2, Anonymous).
- **Interactive Quick Start:** Code snippets with copy-to-clipboard functionality for pip, YAML configurations, and authentication setup.
- **FAQ Accordion & Technical References:** Clear answers for common deployment and architectural questions.
- **Direct GitHub Repository Links:** Links to [https://github.com/michel-cf/log-view-web](https://github.com/michel-cf/log-view-web) for code, issues, and releases.

## Local Preview
To preview this website locally, serve the `web` folder with any static web server:

```bash
# Using Python
python3 -m http.server 8080 --directory web

# Or with npx
npx serve web
```
