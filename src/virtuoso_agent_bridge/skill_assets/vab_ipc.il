; ============================================================================
; vab_ipc.il - IPC Diagnostic & Active Window Summary Helpers
; ============================================================================
procedure(VAB_PingDaemon()
  let((alive)
    alive = boundp('VAB_IpcHandle) && VAB_IpcHandle != 'unbound &&
            car(errset(ipcIsAliveProcess(VAB_IpcHandle) nil))
    list(nil 'alive alive 'pid ipcGetPid() 'daemonPid VAB_LastDaemonPid 'sock VAB_LastSockPath)
  )
)

procedure(VAB_ActiveWindowSummary()
  let((win editCv winCv cv topCvStr instHier maeSess appType)
    win = car(errset(hiGetCurrentWindow() nil))
    editCv = when(win car(errset(geGetEditCellView(win) nil)))
    winCv = when(win car(errset(geGetWindowCellView(win) nil)))
    cv = or(editCv winCv)
    when(winCv && editCv && winCv != editCv
      let((tLib tCell tView)
        tLib = car(errset(winCv~>libName nil))
        tCell = car(errset(winCv~>cellName nil))
        tView = car(errset(winCv~>viewName nil))
        when(stringp(tLib) && stringp(tCell) && stringp(tView)
          topCvStr = sprintf(nil "%s:%s:%s" tLib tCell tView)
        )
      )
      instHier = when(isCallable('geGetInstHier)
        let((ih)
          ih = car(errset(geGetInstHier(win) nil))
          when(stringp(ih) && strlen(ih) > 0 ih)
        )
      )
    )
    maeSess = when(win
      or(car(errset(axlGetWindowSession(win) nil)) car(errset(win~>davSession nil)))
    )
    appType = when(win car(errset(hiGetAppType(win) nil)))
    list(nil
      'window (if win sprintf(nil "%L" win) nil)
      'app appType
      'maestro maeSess
      'lib (when cv cv~>libName)
      'cell (when cv cv~>cellName)
      'view (when cv cv~>viewName)
      'viewType (when cv cv~>cellViewType)
      'modified (when cv car(errset(dbIsCellViewModified(cv) nil)))
      'topCellView topCvStr
      'instHier instHier
    )
  )
)
