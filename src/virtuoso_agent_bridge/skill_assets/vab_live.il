; ============================================================================
; vab_live.il - Live Cellview Inspection, Modal-Free Revert, and Branch Cleanup
; ============================================================================
procedure(VAB_RevertUnsavedCellView(lib cell view)
  let((cv origMode ok method newCv afterMod)
    cv = dbFindOpenCellView(ddGetObj(lib) cell view)
    if(!cv then
      list(nil 'ok nil 'reason "cellview_not_open")
    else
      origMode = cv~>mode
      method = "dbReopen+dbRefreshCellView"
      errset(dbReopen(cv "r") t)
      ok = car(errset(dbRefreshCellView(cv) t))
      newCv = dbFindOpenCellView(ddGetObj(lib) cell view)
      afterMod = when(newCv car(errset(dbIsCellViewModified(newCv) nil)))
      when(!ok || afterMod
        method = "dbPurge+reopen"
        when(car(errset(dbPurge(cv) t))
          newCv = dbOpenCellViewByType(lib cell view nil "r")
        )
        afterMod = when(newCv car(errset(dbIsCellViewModified(newCv) nil)))
      )
      when(newCv && member(origMode '("a" "w"))
        errset(dbReopen(newCv "a") t)
      )
      when(hiGetCurrentWindow()
        errset(hiRedraw(hiGetCurrentWindow()) nil)
      )
      list(nil
        'ok (if !afterMod then t else nil)
        'method method
        'origMode origMode
        'modified afterMod
      )
    )
  )
)

procedure(VAB_DeleteBranchCellView(lib cell branchView)
  let((cv ddObj closed purged deleted)
    closed = 0
    foreach(w hiGetWindowList()
      when(w~>cellView && w~>cellView~>libName == lib &&
           w~>cellView~>cellName == cell && w~>cellView~>viewName == branchView
        errset(hiCloseWindow(w) t)
        closed = closed + 1
      )
    )
    cv = dbFindOpenCellView(ddGetObj(lib) cell branchView)
    when(cv
      errset(dbPurge(cv) t)
      purged = t
    )
    ddObj = ddGetObj(lib cell branchView)
    when(ddObj
      deleted = errset(ddDeleteObj(ddObj) t)
    )
    list(nil
      'ok (if deleted || !ddObj then t else nil)
      'closed closed
      'purged (if purged then t else nil)
      'deleted (if deleted then t else nil)
    )
  )
)
