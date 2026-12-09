; ============================================================================
; vab_init.il - Virtuoso Agent Bridge Auto-Initialization Loader
; ============================================================================
let((addonDir pyEnv daemonEnv mainIl ipcIl liveIl autoStart headlessEnv isGraphic)
  addonDir = simplifyFilename("~/.virtuoso-agent/addon" t)
  when(boundp('VAB_AddonDir) && stringp(VAB_AddonDir) && isDir(VAB_AddonDir)
    addonDir = VAB_AddonDir
  )
  unless(boundp('VAB_PythonExe) && stringp(VAB_PythonExe) && strlen(VAB_PythonExe) > 0
    pyEnv = getShellEnvVar("VIRTUOSO_AGENT_PYTHON")
    VAB_PythonExe = if(stringp(pyEnv) && strlen(pyEnv) > 0 then pyEnv else "/usr/bin/python3")
  )
  unless(boundp('VAB_DaemonScript) && stringp(VAB_DaemonScript) && strlen(VAB_DaemonScript) > 0
    daemonEnv = getShellEnvVar("VIRTUOSO_AGENT_DAEMON")
    VAB_DaemonScript = cond(
      (stringp(daemonEnv) && strlen(daemonEnv) > 0 daemonEnv)
      (isFile(strcat(addonDir "/virtuoso_agent_daemon.py")) strcat(addonDir "/virtuoso_agent_daemon.py"))
      (t "")
    )
  )
  mainIl = strcat(addonDir "/virtuoso_copy_for_ai.il")
  ipcIl = strcat(addonDir "/vab_ipc.il")
  liveIl = strcat(addonDir "/vab_live.il")
  when(isFile(mainIl) errset(load(mainIl) t))
  when(isFile(ipcIl) errset(load(ipcIl) t))
  when(isFile(liveIl) errset(load(liveIl) t))

  ; Skip GUI menu/bindkey registration and default daemon autostart in -nograph / ocean
  ; batch sessions unless explicitly opted in via VIRTUOSO_AGENT_HEADLESS=1 or AUTOSTART=1.
  isGraphic = (isCallable('hiGraphicMode) && car(errset(hiGraphicMode() nil)))
  when(isGraphic && isCallable('VAB_InstallAll)
    errset(VAB_InstallAll() nil)
  )
  autoStart = getShellEnvVar("VIRTUOSO_AGENT_AUTOSTART")
  headlessEnv = getShellEnvVar("VIRTUOSO_AGENT_HEADLESS")
  when(autoStart != "0" &&
       (isGraphic || autoStart == "1" || headlessEnv == "1") &&
       stringp(VAB_DaemonScript) && strlen(VAB_DaemonScript) > 0 && isFile(VAB_DaemonScript)
    when(isCallable('VAB_StartDaemon)
      errset(VAB_StartDaemon() nil)
    )
  )
)
