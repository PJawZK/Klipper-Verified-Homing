# Native calibration lifecycle

- Done: Added reference-free native learning, shared median and spread review, explicit rejection and staging, compatibility metadata and native SAVE_CONFIG readback tests.
- Next: Reconcile current Artsy configuration and review the prepared normal-socket cutover separately.
- Context: Learning never publishes coordinates. The legacy fixture injects trigger and UART behavior and reloads saved configuration without restarting the physical host.
