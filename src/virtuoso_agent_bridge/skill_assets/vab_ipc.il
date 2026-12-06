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
  let((win cv maeSess appType)
    win = car(errset(hiGetCurrentWindow() nil))
    cv = when(win car(errset(geGetWindowCellView(win) nil)))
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
    )
  )
)
