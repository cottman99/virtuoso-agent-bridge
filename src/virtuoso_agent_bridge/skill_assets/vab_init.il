; ============================================================================
; vab_init.il - Virtuoso Agent Bridge Auto-Initialization Loader
; ============================================================================
let((addonDir pyEnv daemonEnv mainIl ipcIl liveIl autoStart)
  addonDir = simplifyFilename("~/.virtuoso-agent/addon" t)
  when(boundp('VAB_AddonDir) && stringp(VAB_AddonDir) && isDir(VAB_AddonDir)
    addonDir = VAB_AddonDir
  )
  unless(boundp('VAB_PythonExe) && strlen(VAB_PythonExe) > 0
    pyEnv = getShellEnvVar("VIRTUOSO_AGENT_PYTHON")
    VAB_PythonExe = if(pyEnv && strlen(pyEnv) > 0 then pyEnv else "/usr/bin/python3")
  )
  unless(boundp('VAB_DaemonScript) && strlen(VAB_DaemonScript) > 0
    daemonEnv = getShellEnvVar("VIRTUOSO_AGENT_DAEMON")
    VAB_DaemonScript = cond(
      (daemonEnv && strlen(daemonEnv) > 0 daemonEnv)
      (isFile(strcat(addonDir "/virtuoso_agent_daemon.py")) strcat(addonDir "/virtuoso_agent_daemon.py"))
      (t "")
    )
  )
  mainIl = strcat(addonDir "/virtuoso_copy_for_ai.il")
  ipcIl = strcat(addonDir "/vab_ipc.il")
  liveIl = strcat(addonDir "/vab_live.il")
  when(isFile(mainIl) load(mainIl))
  when(isFile(ipcIl) load(ipcIl))
  when(isFile(liveIl) load(liveIl))
  when(isCallable('VAB_InstallAll)
    errset(VAB_InstallAll() nil)
  )
  autoStart = getShellEnvVar("VIRTUOSO_AGENT_AUTOSTART")
  when(autoStart != "0" && strlen(VAB_DaemonScript) > 0 && isFile(VAB_DaemonScript)
    when(isCallable('VAB_StartDaemon)
      errset(VAB_StartDaemon() nil)
    )
  )
)
