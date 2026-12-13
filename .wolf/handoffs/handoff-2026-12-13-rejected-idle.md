# Rejected-reference idle lifecycle

- Done: Recorded Artsy G28 acceptance and the restricted-span rejection. Reproduced the native idle template failure with the motion fence latched and added scoped lifecycle admission. Native motor-off invalidates axes and leaves the rejection in force until a successful retry.
- Next: Review CI before any separately authorized deployment. Validate the idle lifecycle under an independently authorized, safe acceptance scenario. Do not reproduce an overheated stall or rely on the observed short span for autonomous recovery.
- Context: Runtime failure evidence is owner reported. The patch is separate from the already published Artsy updater and was not deployed.
