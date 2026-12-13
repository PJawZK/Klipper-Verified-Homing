# Symmetric release and Artsy live telemetry

- Five adaptive physical observations had 0.025 mm commanded span spread. During the recorded candidate window the controllers reported zero invalid bytes and HBB retransmits were static. Recorded transport and driver restoration were confirmed.
- Added a measured final 5 mm inward release in paired observations after Y−. Adaptive missing and suspect triggers skip it. The trigger-to-trigger span is computed before release. A failed release cannot report success or permit automatic rollback.
- Fresh original rollback now waits within existing telemetry budget when only idle_timeout is still Printing and print state and virtual SD are idle. It still requires a positively confirmed idle sample.
