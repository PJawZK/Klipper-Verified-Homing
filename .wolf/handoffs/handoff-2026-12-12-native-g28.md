# Native G28 per-axis integration

- Done: Recorded owner XY acceptance on 575f17b and implemented policy-gated native G28 rail dispatch on the legacy pin. The policy fixture exercises native ordering and wrappers.
- Next: Review CI and the machine policy, macro current ownership and wrapper movement before preparing any physical candidate. Keep autonomous restricted starts and virtual SD fenced.
- Context: Runtime reliability changes remain separate. The G28 patch is separate from the installed updater. No physical deployment or motion.
