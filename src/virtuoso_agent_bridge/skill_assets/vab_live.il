; ============================================================================
; vab_live.il - Live Cellview Inspection, Modal-Free Revert, and Branch Cleanup
; ============================================================================
procedure(VAB_RevertUnsavedCellView(lib cell view)
  let((libObj cv origMode ok method newCv afterMod targetCv curWin wins)
    libObj = car(errset(ddGetObj(lib) nil))
    cv = when(libObj car(errset(dbFindOpenCellView(libObj cell view) nil)))
    if(!cv then
      list(nil 'ok nil 'reason "cellview_not_open")
    else
      origMode = cv~>mode
      method = "dbReopen+dbRefreshCellView"
      errset(dbReopen(cv "r") t)
      ok = car(errset(dbRefreshCellView(cv) t))
      newCv = car(errset(dbFindOpenCellView(libObj cell view) nil))
      afterMod = when(newCv car(errset(dbIsCellViewModified(newCv) nil)))
      when(!ok || !newCv || afterMod
        method = "dbPurge+reopen"
        targetCv = or(newCv cv)
        when(car(errset(dbPurge(targetCv) t))
          newCv = car(errset(dbOpenCellViewByType(lib cell view nil "r") nil))
        )
        afterMod = when(newCv car(errset(dbIsCellViewModified(newCv) nil)))
      )
      when(newCv && member(origMode '("a" "w"))
        errset(dbReopen(newCv "a") t)
      )
      when(isCallable('hiGetWindowList) && isCallable('hiRedraw)
        wins = car(errset(hiGetWindowList() nil))
        when(listp(wins)
          foreach(w wins
            let((wCv eCv)
              wCv = car(errset(geGetWindowCellView(w) nil))
              eCv = car(errset(geGetEditCellView(w) nil))
              when((wCv && wCv~>libName == lib && wCv~>cellName == cell && wCv~>viewName == view) ||
                   (eCv && eCv~>libName == lib && eCv~>cellName == cell && eCv~>viewName == view)
                errset(hiRedraw(w) nil)
              )
            )
          )
        )
      )
      when(isCallable('hiGetCurrentWindow) && isCallable('hiRedraw)
        curWin = car(errset(hiGetCurrentWindow() nil))
        when(curWin
          errset(hiRedraw(curWin) nil)
        )
      )
      list(nil
        'ok (if newCv && !afterMod then t else nil)
        'method method
        'origMode origMode
        'modified (if newCv then afterMod else t)
      )
    )
  )
)

procedure(VAB_DeleteBranchCellView(lib cell branchView)
  let((libObj cv ddObj closed purged deleted wins)
    closed = 0
    when(isCallable('hiGetWindowList)
      wins = car(errset(hiGetWindowList() nil))
      when(listp(wins)
        foreach(w wins
          let((wCv eCv)
            wCv = or(car(errset(geGetWindowCellView(w) nil)) car(errset(w~>cellView nil)))
            eCv = car(errset(geGetEditCellView(w) nil))
            when((wCv && wCv~>libName == lib && wCv~>cellName == cell && wCv~>viewName == branchView) ||
                 (eCv && eCv~>libName == lib && eCv~>cellName == cell && eCv~>viewName == branchView)
              errset(hiCloseWindow(w) t)
              closed = closed + 1
            )
          )
        )
      )
    )
    libObj = car(errset(ddGetObj(lib) nil))
    cv = when(libObj car(errset(dbFindOpenCellView(libObj cell branchView) nil)))
    when(cv
      errset(dbPurge(cv) t)
      purged = t
    )
    ddObj = car(errset(ddGetObj(lib cell branchView) nil))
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
