# Penpot geometry controls (wap-204, #231)

Run synthetic controls with `python3 -m unittest tests.test_penpot_diagnostic`.
For a new instrumented trial, use `python3 scripts/penpot_diagnostic.py < private-bundle.json`
offline, on the harness side only. Never expose the bundle, authentication, or backend route to the agent.
This compares captured observations, not live pages. It never writes grades.

- Identify the intended button rectangle independently of its width **before** editing. Record its stable
  shape ID as `target_layer_id`; a field ref, selection index or layer name is not a shape ID.
- Capture `before_grouping` after editing, `after_grouping` immediately after confirming the group operation,
  and `after_reload` after reopening the saved file. Supply each as an array of shapes or a Penpot page
  object map. Example synthetic stage: `[{"id":"target","type":"rect","width":700,"height":200}]`.
- `backend_responses` is a list of independent authoritative file reads of the same revision after save.
  Use the same shape format. Retain numeric dimensions, not strings from UI inputs.
- Optional `input_readback`: `{"values":["700"],"selected_layer_id":"target","committed":false}`.
  Only set `committed` when directly observed. A number in an input list is not a commit signal.
- Optional `grader_width_passed` is the boolean outcome of the corresponding width check, not overall success.
  A disagreement warrants review, not automatic rescoring or a claim of a grader defect.

`verified` means only that the same rectangle was 700 × 200 at all stages. It does not verify group membership,
fill, corner radius or other rubric items. `target_selection`, `ui_commit`, `grouping_mutation` and `persistence`
describe observed patterns, not proof of causality. Missing IDs, duplicate targets, inconsistent reads or a bare
width readback cannot establish the cause of the historical 4/6 trial. Keep it unchanged.
