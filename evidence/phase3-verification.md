# Phase 3 verification

Broad run: 349 passed, 4 failed, 6 skipped. The four flags were the regenerated validation table, test fixtures for saved step inputs/profile context, and an old hard-coded engine version. All four passed on a final targeted rerun. Additional final core suite: 22 passed. Final workbook and research suite: 19 passed. New Phase 3 browser and updated existing single-workflow browser passed. Both static German dictionary checks passed. The broad suite was not repeated after the final fixes; executed outputs are retained alongside this record.

A real saved reinforced city was checked through authenticated API entry points: Home 24 accepted the tested additional 10 kW bound, the selected two-home group passed at 0/5/11 kW per home, a saved request day simulation completed and the German workbook exported. The example workbook and JSON contain these saved study results.

Tests ran on Linux and Chromium. Windows launcher and Excel desktop visual rendering were not executed here. The browser test helper uses Playwright and CHROMIUM_BIN when supplied. One upstream Starlette/httpx deprecation warning remains. No new full-network PowerFactory validation was executed.
