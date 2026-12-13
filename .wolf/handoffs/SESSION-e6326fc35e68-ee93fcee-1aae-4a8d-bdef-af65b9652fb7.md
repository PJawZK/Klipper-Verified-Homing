# Adaptive repeat after the Klipper motion timer settles

- Artsy Auto passed at 240.8250 mm. The first double-check run passed at 240.8125 mm. The supervisor stopped before run two with print standby, inactive virtual SD and transient idle_timeout Printing. Original Klippy recovered alone and Moonraker reconnected.
- Retry only the post-run timer state inside the existing telemetry window. Require a Ready or Idle sample and recheck candidate ownership before the repeat. Regression tests cover success, deadline expiry and active virtual SD rejection.
- Next acceptance is a separately authorized attended automatic second run. No hardware was accessed for the fix.
