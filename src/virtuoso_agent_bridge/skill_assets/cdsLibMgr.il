; ============================================================================
; cdsLibMgr.il - Virtuoso Agent Bridge Library Manager Menu Extension
; Flat LCVltcv popup item calling 6-argument VabLibMgrCopyCB in Virtuoso CIW.
; ============================================================================
lmgrCreateMenuItem(
  "vabLibMgrCopyAI"
  "simple"
  '(
    ("label" "Copy for AI")
    ("callback" ("VabLibMgrCopyCB"))
  )
)
lmgrAddMenuItems("popup" "LCVltcv" '("vabLibMgrCopyAI"))
