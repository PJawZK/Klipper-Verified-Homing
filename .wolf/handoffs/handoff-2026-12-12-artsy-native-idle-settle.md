# Native cutover restart idle settle

- Done: Owner report confirmed all four MCUs and the ordinary Moonraker interfaces, followed by rollback on a post-restart idle timer state. Native startup now waits within the existing telemetry deadline for Ready or Idle, requiring no active job and all other stationary gates on every sample.
- Next: After CI, retry the attended stationary cutover with the corrected pins.
- Context: Rollback restored the original unit and config, reconnected Moonraker and restored staged source hashes. No motion was authorized.
