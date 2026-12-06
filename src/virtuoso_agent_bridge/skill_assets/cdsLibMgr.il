; ============================================================================
; cdsLibMgr.il - Virtuoso Agent Bridge Library Manager Menu Extension
; Registers top-bar "EDA Agent" menu AND flat LCVltcv right-click popup item
; calling 6-argument VabLibMgrCopyCB in Virtuoso CIW.
; Per Cadence lmgrAddMenuItems spec, items must belong to a banner menu to
; appear in pop-up sets ("LCVltcv").
; ============================================================================
lmgrCreateMenu(
  "vabEdaAgentMenu"
  '(
    ("label" "EDA Agent")
  )
)
lmgrCreateMenuItem(
  "vabLibMgrCopyAI"
  "simple"
  '(
    ("label" "Copy for AI")
    ("callback" ("VabLibMgrCopyCB"))
  )
)
lmgrAddMenuItems("vabEdaAgentMenu" "LCVltcv" '("vabLibMgrCopyAI"))
lmgrAddMenuItems("menuBar" "" '("vabEdaAgentMenu"))
