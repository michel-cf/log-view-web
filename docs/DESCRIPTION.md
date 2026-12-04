# Project Description

A log file viewer that can be run on Windows and Linux. The application will allow users to view log files in a user-friendly interface, with features such as filtering, searching, and highlighting of log entries. The application will be designed to handle large log files efficiently and provide a responsive user experience.

Unlike systems like the ELK stack, this application will remain lightweight and will not require a large centralized data platform. The completed Phase 2 application accepts browser uploads, rolled/compressed snapshots, and live main files from YAML-configured local server directories. It reads files directly rather than storing their contents in a database. Remote-server file access remains future work.

Phase 2 is a single-user Windows application bound to loopback. SQLite stores
shared parser definitions, file/family settings, and saved filters. URLs restore
configured file and named-filter selection; browser localStorage restores filter
drafts. Upload contents are not persisted. Phase 3 will introduce user identity
and access control; per-user log-file history is deferred until after that user
system. See the [completion record](../README.md#phase-2-completion-record).

Files may be actively written while they are being viewed. For files on other
servers, a lightweight agent or equivalent service may be installed to provide
secure file access to the main application. Search is intended to cover the
entire available result, not only the current configurable display buffer
(10,000 physical lines by default).

It will use minimal memory and CPU resources, making it suitable for use on low-end machines or in resource-constrained environments. The application will be built using modern programming languages and frameworks, ensuring maintainability and extensibility for future enhancements.

Health and performance monitoring will be included to ensure that the application runs smoothly and efficiently, even when handling large log files. The application will also include error handling (including Sentry support) and logging features to help diagnose issues and improve the user experience.

Authentication and authorization will be implemented using a simple config file. The main authentication provider will be using remote systems like LDAP or Active Directory, but the application will also support local authentication for users who do not have access to these systems using config files, no web based user management is currently on the roadmap. The application will be designed with security best practices in mind, ensuring that user data is protected and that the application is resistant to common security threats.

## Technology Stack
- Programming Language: Python
- Server Framework: Flask (for the backend)
- Frontend Framework: Vue.js (for the user interface)

## Out of scope
- Web-based user management
- Support for log file formats other than plain text (e.g., JSON, XML)
- SSL support. If SSL is required, it will be handled by a reverse proxy (e.g., Nginx) in front of the application.