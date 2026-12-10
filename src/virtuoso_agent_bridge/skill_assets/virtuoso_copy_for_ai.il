; ============================================================================
; virtuoso_copy_for_ai.il - Virtuoso Agent Bridge SKILL Runtime & Copy for AI
;
; Compatible with Cadence Virtuoso IC6.1.8 and IC25.1.
; Incorporates R1 empirically verified menu, popup, Menu Builder, Maestro,
; ViVA, Library Manager, BindKey, IPC line-buffering, and anti-overwrite hooks.
; ============================================================================

; ----------------------------------------------------------------------------
; Global State (safe across reload())
; ----------------------------------------------------------------------------
unless(boundp('VAB_IpcHandle) VAB_IpcHandle = 'unbound)
unless(boundp('VAB_IpcRxBuf) VAB_IpcRxBuf = "")
unless(boundp('VAB_LastDaemonPid) VAB_LastDaemonPid = nil)
unless(boundp('VAB_LastSockPath) VAB_LastSockPath = "")
unless(boundp('VAB_StderrBuf) VAB_StderrBuf = "")
unless(boundp('VAB_StderrLineBuf) VAB_StderrLineBuf = "")
unless(boundp('VAB_CachedHostname) VAB_CachedHostname = nil)
unless(boundp('VAB_PrivateDirsApplied) VAB_PrivateDirsApplied = makeTable("vabPrivateDirs" nil))
unless(boundp('VAB_IdCounter) VAB_IdCounter = 0)
unless(boundp('VAB_RngSeeded) VAB_RngSeeded = nil)
unless(boundp('VAB_MenuInstalled) VAB_MenuInstalled = nil)
unless(boundp('VAB_BindKeysInstalled) VAB_BindKeysInstalled = nil)
unless(boundp('VAB_CurWinTriggerInstalled) VAB_CurWinTriggerInstalled = nil)
unless(boundp('VAB_VivaHookInstalled) VAB_VivaHookInstalled = nil)
unless(boundp('VAB_MenuBuilderInstalled) VAB_MenuBuilderInstalled = nil)
unless(boundp('VAB_MbLayoutInstalled) VAB_MbLayoutInstalled = nil)
unless(boundp('VAB_MbSchInstalled) VAB_MbSchInstalled = nil)
unless(boundp('VAB_MbSymInstalled) VAB_MbSymInstalled = nil)
unless(boundp('VAB_HistoryMenuInstalled) VAB_HistoryMenuInstalled = nil)
unless(boundp('VAB_ResultMenuInstalled) VAB_ResultMenuInstalled = nil)
unless(boundp('VAB_PrevHistoryMenuFn) VAB_PrevHistoryMenuFn = nil)
unless(boundp('VAB_PrevResultMenuFn) VAB_PrevResultMenuFn = nil)
unless(boundp('VAB_OurHistoryMenuFn) VAB_OurHistoryMenuFn = nil)
unless(boundp('VAB_OurResultMenuFn) VAB_OurResultMenuFn = nil)
unless(boundp('VAB_InHistoryMenuHook) VAB_InHistoryMenuHook = nil)
unless(boundp('VAB_InResultMenuHook) VAB_InResultMenuHook = nil)
unless(boundp('VAB_DaemonReadyFile) VAB_DaemonReadyFile = "")

; Default Maestro callback conflict policy: "chain" | "preserve" | "override" | "off"
unless(boundp('VAB_MaestroHookPolicy)
  VAB_MaestroHookPolicy = let((envPol)
    envPol = getShellEnvVar("VIRTUOSO_AGENT_MAESTRO_HOOK_POLICY")
    if(envPol && strlen(envPol) > 0 then lowerCase(envPol) else "chain")
  )
)

; Explicit opt-in flag (default nil) for non-destructive Maestro history/result hooks
unless(boundp('VAB_PythonExe)
  VAB_PythonExe = let((envPy)
    envPy = getShellEnvVar("VIRTUOSO_AGENT_PYTHON")
    if(envPy && strlen(envPy) > 0 then envPy else "/usr/bin/python3")
  )
)

unless(boundp('VAB_DaemonScript)
  VAB_DaemonScript = let((envDaemon)
    envDaemon = getShellEnvVar("VIRTUOSO_AGENT_DAEMON")
    if(envDaemon && strlen(envDaemon) > 0 then envDaemon else "")
  )
)

; ----------------------------------------------------------------------------
; Agent Home & Directory Helpers
; ----------------------------------------------------------------------------
procedure(VAB_AgentHome()
  let((envData envHome raw)
    envData = getShellEnvVar("VIRTUOSO_AGENT_DATA_DIR")
    envHome = getShellEnvVar("VIRTUOSO_AGENT_HOME")
    raw = cond(
      (envData && strlen(envData) > 0 envData)
      (envHome && strlen(envHome) > 0 envHome)
      (t "~/.virtuoso-agent")
    )
    simplifyFilename(raw t)
  )
)

procedure(VAB_EnsureDir(path)
  unless(isDir(path)
    createDirHier(path)
  )
  unless(boundp('VAB_PrivateDirsApplied) && tablep(VAB_PrivateDirsApplied)
    VAB_PrivateDirsApplied = makeTable("vabPrivateDirs" nil)
  )
  when(isDir(path) && !VAB_PrivateDirsApplied[path]
    VAB_PrivateDirsApplied[path] = t
    errset(system(sprintf(nil "chmod 700 %s 2>/dev/null" VAB_ShQuote(path))) nil)
  )
  path
)

procedure(VAB_ContextsDir()
  let((home)
    home = VAB_EnsureDir(VAB_AgentHome())
    VAB_EnsureDir(strcat(home "/contexts"))
  )
)

procedure(VAB_SessionsDir()
  let((home)
    home = VAB_EnsureDir(VAB_AgentHome())
    VAB_EnsureDir(strcat(home "/sessions"))
  )
)

; ----------------------------------------------------------------------------
; String / JSON / Time / ID Helpers (Pure SKILL, zero subprocess overhead)
; ----------------------------------------------------------------------------
procedure(VAB_TrimStr(str)
  if(!stringp(str) then
    ""
  else
    let((n start end)
      n = strlen(str)
      start = 1
      end = n
      while(start <= end && member(substring(str start 1) '(" " "\t" "\r" "\n"))
        start = start + 1
      )
      while(end >= start && member(substring(str end 1) '(" " "\t" "\r" "\n"))
        end = end - 1
      )
      if(start <= end then substring(str start end - start + 1) else "")
    )
  )
)

procedure(VAB_NonEmptyStr(val)
  let((s)
    s = VAB_SafeStr(val)
    when(stringp(s) && strlen(s) > 0 s)
  )
)

procedure(VAB_JsonEscape(str)
  if(!str then
    ""
  else
    let((txt n i ch out sym code)
      txt = if(stringp(str) str sprintf(nil "%L" str))
      n = strlen(txt)
      out = ""
      for(i 1 n
        ch = substring(txt i 1)
        out = strcat(out
          cond(
            (ch == "\\" "\\\\")
            (ch == "\"" "\\\"")
            (ch == "\n" "\\n")
            (ch == "\r" "\\r")
            (ch == "\t" "\\t")
            (strcmp(ch " ") >= 0 ch)
            (t
              sym = car(errset(stringToSymbol(ch) nil))
              code = when(sym car(errset(charToInt(sym) nil)))
              cond(
                (numberp(code) && code == 8 "\\b")
                (numberp(code) && code == 12 "\\f")
                (numberp(code) && code >= 0 && code < 32 sprintf(nil "\\u%04x" code))
                (t ch)
              )
            )
          )
        )
      )
      out
    )
  )
)

procedure(VAB_JsonString(val)
  if(val then
    sprintf(nil "\"%s\"" VAB_JsonEscape(val))
  else
    "null"
  )
)

procedure(VAB_HtmlEscape(str)
  if(!str then
    ""
  else
    let((txt n i ch out)
      txt = if(stringp(str) str sprintf(nil "%L" str))
      n = strlen(txt)
      out = ""
      for(i 1 n
        ch = substring(txt i 1)
        out = strcat(out
          cond(
            (ch == "&" "&amp;")
            (ch == "<" "&lt;")
            (ch == ">" "&gt;")
            (ch == "\"" "&quot;")
            (t ch)
          )
        )
      )
      out
    )
  )
)

procedure(VAB_SanitizeLabel(label)
  let((txt n i ch out)
    txt = if(stringp(label) label "Virtuoso")
    n = strlen(txt)
    out = ""
    for(i 1 n
      ch = substring(txt i 1)
      out = strcat(out
        cond(
          (ch == "]" ")")
          (ch == "\n" " ")
          (ch == "\r" " ")
          (t ch)
        )
      )
    )
    out
  )
)

procedure(VAB_Hostname()
  unless(boundp('VAB_CachedHostname) && stringp(VAB_CachedHostname) && strlen(VAB_CachedHostname) > 0
    let((h port line)
      h = or(
        VAB_NonEmptyStr(getShellEnvVar("HOSTNAME"))
        VAB_NonEmptyStr(getShellEnvVar("HOST"))
      )
      when(!h
        foreach(hFile '("/proc/sys/kernel/hostname" "/etc/hostname")
          when(!h && isFile(hFile)
            port = car(errset(infile(hFile) nil))
            when(port
              line = car(errset(gets(line port) nil))
              errset(close(port) nil)
              when(stringp(line)
                h = VAB_NonEmptyStr(VAB_TrimStr(line))
              )
            )
          )
        )
      )
      VAB_CachedHostname = or(h "localhost")
    )
  )
  VAB_CachedHostname
)

procedure(VAB_ShortHost(host)
  let((parts atParts)
    atParts = parseString(host "@")
    parts = parseString(car(last(atParts)) ".")
    if(parts && car(parts) then car(parts) else host)
  )
)

procedure(VAB_Pad2(n)
  sprintf(nil "%02d" n)
)

procedure(VAB_MonthNum(monStr)
  let((low)
    low = lowerCase(monStr)
    cond(
      (low == "jan" 1) (low == "feb" 2) (low == "mar" 3) (low == "apr" 4)
      (low == "may" 5) (low == "jun" 6) (low == "jul" 7) (low == "aug" 8)
      (low == "sep" 9) (low == "oct" 10) (low == "nov" 11) (low == "dec" 12)
      (t 1)
    )
  )
)

procedure(VAB_UtcNow()
  ; Convert POSIX UTC epoch seconds (stringToTime(getCurrentTime())) to true UTC ISO-8601
  ; via Howard Hinnant's civil-from-days integer arithmetic (zero subprocess / TZ drift).
  let((epoch sec rem minute hour days z era doe yoe y doy mp d m)
    epoch = car(errset(stringToTime(getCurrentTime()) nil))
    if(fixp(epoch) && epoch >= 0 then
      sec = mod(epoch 60)
      rem = epoch / 60
      minute = mod(rem 60)
      rem = rem / 60
      hour = mod(rem 24)
      days = rem / 24
      z = days + 719468
      era = z / 146097
      doe = z - era * 146097
      yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365
      y = yoe + era * 400
      doy = doe - (365 * yoe + yoe / 4 - yoe / 100)
      mp = (5 * doy + 2) / 153
      d = doy - (153 * mp + 2) / 5 + 1
      m = mp + (if mp < 10 then 3 else -9)
      when(m <= 2 y = y + 1)
      sprintf(nil "%04d-%02d-%02dT%02d:%02d:%02dZ" y m d hour minute sec)
    else
      "1970-01-01T00:00:00Z"
    )
  )
)

procedure(VAB_MintHexId()
  unless(VAB_RngSeeded
    errset(srandom(ipcGetPid() + stringToTime(getCurrentTime())) nil)
    VAB_RngSeeded = t
  )
  VAB_IdCounter = VAB_IdCounter + 1
  let((a b)
    a = mod(abs(random(65536)) + VAB_IdCounter * 131 + ipcGetPid() 65536)
    b = mod(abs(random(65536)) + stringToTime(getCurrentTime()) + VAB_IdCounter 65536)
    sprintf(nil "%04x%04x" a b)
  )
)

procedure(VAB_ExtractVersion()
  let((found raw toks)
    found = nil
    foreach(raw list(car(errset(getVersion(t) nil)) car(errset(getVersion() nil)))
      when(stringp(raw) && !found
        toks = parseString(raw " \t\n")
        foreach(tok toks
          when(!found && strlen(tok) >= 4 && substring(tok 1 2) == "IC"
            found = tok
          )
        )
      )
    )
    or(found car(parseString(or(car(errset(getVersion(t) nil)) "IC") " \t\n")) "IC")
  )
)

procedure(VAB_ShQuote(str)
  let((txt n i ch out)
    txt = if(stringp(str) str "")
    n = strlen(txt)
    out = "'"
    for(i 1 n
      ch = substring(txt i 1)
      out = strcat(out (if ch == "'" "'\"'\"'" ch))
    )
    strcat(out "'")
  )
)

procedure(VAB_UrlEncode(str)
  let((n i ch out code sym)
    n = strlen(str)
    out = ""
    for(i 1 n
      ch = substring(str i 1)
      cond(
        ((strcmp(ch "0") >= 0 && strcmp(ch "9") <= 0) ||
         (strcmp(ch "A") >= 0 && strcmp(ch "Z") <= 0) ||
         (strcmp(ch "a") >= 0 && strcmp(ch "z") <= 0) ||
         ch == "-" || ch == "_" || ch == "." || ch == "~"
          out = strcat(out ch)
        )
        (ch == ":" out = strcat(out "%3A"))
        (ch == "/" out = strcat(out "%2F"))
        (t
          sym = car(errset(stringToSymbol(ch) nil))
          code = when(sym car(errset(charToInt(sym) nil)))
          out = strcat(out (if numberp(code) sprintf(nil "%%%02X" code) "%25"))
        )
      )
    )
    out
  )
)

procedure(VAB_CopyLinkFormat()
  let((fmt)
    fmt = getShellEnvVar("EDA_COPY_LINK_FORMAT")
    fmt = if(fmt && strlen(fmt) > 0 then lowerCase(fmt) else "mcp-resource")
    if(member(fmt '("mcp-resource" "eda" "at")) then fmt else "mcp-resource")
  )
)

procedure(VAB_McpServerName()
  let((srv)
    srv = getShellEnvVar("EDA_MCP_SERVER_NAME")
    if(srv && strlen(srv) > 0 then srv else "eda-bridge-runtime")
  )
)

procedure(VAB_FormatCopyLink(cid label)
  let((fmt server cleanLabel uri)
    fmt = VAB_CopyLinkFormat()
    server = VAB_McpServerName()
    cleanLabel = VAB_SanitizeLabel(label)
    uri = sprintf(nil "eda://c/%s" cid)
    cond(
      (fmt == "eda"
        sprintf(nil "[%s](%s)" cleanLabel uri)
      )
      (fmt == "at"
        sprintf(nil "@%s:%s" server uri)
      )
      (t
        sprintf(nil "[%s](mcp-resource://%s/%s)"
          cleanLabel
          VAB_UrlEncode(server)
          VAB_UrlEncode(uri)
        )
      )
    )
  )
)

procedure(VAB_CopyHtmlEnabled()
  let((raw)
    raw = getShellEnvVar("EDA_COPY_HTML")
    if(raw && strlen(raw) > 0 then
      !member(lowerCase(raw) '("0" "false" "no" "off"))
    else
      t
    )
  )
)

procedure(VAB_PushClipboard(text @optional (label nil) (uri nil))
  let((okClip okSel disp htmlStr clipJson)
    ; Push X11 CLIPBOARD (Ctrl+V) & PRIMARY ('selection) in pure SKILL (<15 ms).
    okClip = car(errset(hiSetClipboard(text 'clipboard) nil))
    okSel = car(errset(hiSetClipboard(text 'selection) nil))
    ; Async sidecar X11 text/html enhancement when daemon IPC pipe is alive.
    when(VAB_CopyHtmlEnabled() &&
         boundp('VAB_IpcHandle) && VAB_IpcHandle != 'unbound &&
         car(errset(ipcIsAliveProcess(VAB_IpcHandle) nil))
      disp = or(getShellEnvVar("DISPLAY") "")
      when(strlen(disp) > 0
        htmlStr = if(uri && strlen(uri) > 0 then
          sprintf(nil "<a href=\"%s\" data-eda-uri=\"%s\">%s</a>"
            VAB_HtmlEscape(uri) VAB_HtmlEscape(uri) VAB_HtmlEscape(or(label text))
          )
        else
          sprintf(nil "<span>%s</span>" VAB_HtmlEscape(text))
        )
        clipJson = sprintf(nil
          "@@VA_CLIP_HTML:{\"plain\": %s, \"html\": %s, \"display\": %s}@@\n"
          VAB_JsonString(text)
          VAB_JsonString(htmlStr)
          VAB_JsonString(disp)
        )
        errset(ipcWriteProcess(VAB_IpcHandle clipJson) nil)
      )
    )
    or(okClip okSel)
  )
)

; ----------------------------------------------------------------------------
; Ring Prune & Atomic JSON Context Persistence
; ----------------------------------------------------------------------------
procedure(VAB_PruneContexts(ctxDir)
  let((allFiles jsonFiles sortedPairs oldestPath count)
    allFiles = car(errset(getDirFiles(ctxDir) nil))
    when(listp(allFiles)
      jsonFiles = '()
      foreach(fname allFiles
        when(strlen(fname) > 5 && substring(fname strlen(fname) - 4 5) == ".json"
          let((fpath)
            fpath = strcat(ctxDir "/" fname)
            when(isFile(fpath)
              jsonFiles = cons(fpath jsonFiles)
            )
          )
        )
      )
      count = length(jsonFiles)
      when(count > 220
        sortedPairs = foreach(mapcar fpath jsonFiles
          list(or(car(errset(fileTimeModified(fpath) nil)) 0) fpath)
        )
        sortedPairs = sort(sortedPairs lambda((a b) car(a) < car(b)))
        while(count > 200 && sortedPairs
          oldestPath = cadr(car(sortedPairs))
          errset(deleteFile(oldestPath) nil)
          sortedPairs = cdr(sortedPairs)
          count = count - 1
        )
      )
    )
  )
)

procedure(VAB_JsonValue(val)
  cond(
    (val == '__vab_true "true")
    (val == '__vab_false "false")
    (!val "null")
    (fixp(val) sprintf(nil "%d" val))
    (floatp(val) sprintf(nil "%.6g" val))
    (t VAB_JsonString(val))
  )
)

procedure(VAB_ResolvePrimaryViewFile(path @optional (viewName nil))
  let((clean lowView candidates found cand files)
    clean = VAB_NonEmptyStr(path)
    cond(
      (!clean nil)
      (isFile(clean) clean)
      (isDir(clean)
        lowView = if(stringp(viewName) lowerCase(viewName) "")
        candidates = cond(
          (lowView == "maestro" || index(lowView "adexl")
            '("maestro.sdb" "data.dm" "sch.oa" "layout.oa" "symbol.oa")
          )
          (index(lowView "layout")
            '("layout.oa" "sch.oa" "symbol.oa" "maestro.sdb")
          )
          (index(lowView "symbol")
            '("symbol.oa" "sch.oa" "layout.oa" "maestro.sdb")
          )
          (t
            '("sch.oa" "layout.oa" "symbol.oa" "maestro.sdb")
          )
        )
        found = nil
        foreach(fname candidates
          when(!found
            cand = strcat(clean "/" fname)
            when(isFile(cand)
              found = cand
            )
          )
        )
        unless(found
          files = car(errset(getDirFiles(clean) nil))
          when(listp(files)
            foreach(fname files
              when(!found &&
                   ((strlen(fname) > 3 && substring(fname strlen(fname) - 2 3) == ".oa") ||
                    (strlen(fname) > 4 && substring(fname strlen(fname) - 3 4) == ".sdb"))
                cand = strcat(clean "/" fname)
                when(isFile(cand)
                  found = cand
                )
              )
            )
          )
        )
        or(found clean)
      )
      (t clean)
    )
  )
)

procedure(VAB_WriteContextJson(
  edaTag editor scope wsPath designStr shortDesign
  items unionBox modified mtime mtimePath
  @optional (extraSessionPairs nil) (totalSelected nil)
)
  let((host shortHost edaVer cid uri label markdown copyText
       pid sock disp ctxDir tmpPath finalPath port itemJsonList
       mtimeNsStr effTotal sessionParts revParts pathIsDir renamed clipOk)
    itemJsonList = foreach(mapcar it items VAB_SelectionItemJson(it))
    host = VAB_Hostname()
    shortHost = VAB_ShortHost(host)
    edaVer = VAB_ExtractVersion()
    cid = VAB_MintHexId()
    uri = sprintf(nil "eda://c/%s" cid)
    effTotal = if(fixp(totalSelected) && totalSelected > length(items)
      totalSelected
      length(items)
    )

    let((selSummary edaTitle)
      selSummary = VAB_SelectionSummaryLabel(items effTotal)
      edaTitle = if(edaTag == "maestro" then "Maestro" else "Virtuoso")
      label = if(strlen(selSummary) > 0
        sprintf(nil "%s@%s · %s · %s" edaTitle shortHost shortDesign selSummary)
        sprintf(nil "%s@%s · %s" edaTitle shortHost shortDesign)
      )
    )
    markdown = sprintf(nil "[%s](%s)" VAB_SanitizeLabel(label) uri)
    copyText = VAB_FormatCopyLink(cid label)

    pid = ipcGetPid()
    sock = if(strlen(VAB_LastSockPath) > 0
      VAB_LastSockPath
      sprintf(nil "%s/%d.sock" VAB_SessionsDir() pid)
    )
    disp = or(getShellEnvVar("DISPLAY") "")
    mtimeNsStr = if(numberp(mtime) && mtime > 0
      sprintf(nil "%d000000000" mtime)
      "null"
    )
    pathIsDir = (stringp(mtimePath) && strlen(mtimePath) > 0 && isDir(mtimePath) && !isFile(mtimePath))

    sessionParts = list(
      sprintf(nil "\"pid\": %d" pid)
      sprintf(nil "\"sock\": %s" VAB_JsonString(sock))
      sprintf(nil "\"display\": %s" VAB_JsonString(disp))
    )
    when(listp(extraSessionPairs)
      foreach(pair extraSessionPairs
        when(listp(pair) && stringp(car(pair)) && cadr(pair)
          sessionParts = append(sessionParts list(
            sprintf(nil "\"%s\": %s" VAB_JsonEscape(car(pair)) VAB_JsonValue(cadr(pair)))
          ))
        )
      )
    )
    when(effTotal > length(items)
      sessionParts = append(sessionParts list(
        sprintf(nil "\"total_selected\": %d" effTotal)
      ))
    )

    revParts = list(
      "\"kind\": \"db_modified\""
      sprintf(nil "\"modified\": %s" modified)
      sprintf(nil "\"mtime\": %d" or(mtime 0))
      sprintf(nil "\"stat_mtime_ns\": %s" mtimeNsStr)
      sprintf(nil "\"path\": %s" VAB_JsonString(mtimePath))
    )
    when(pathIsDir
      revParts = append(revParts list("\"path_is_dir\": true"))
    )

    ctxDir = VAB_ContextsDir()
    tmpPath = sprintf(nil "%s/%s.json.tmp.%d" ctxDir cid pid)
    finalPath = sprintf(nil "%s/%s.json" ctxDir cid)

    port = car(errset(outfile(tmpPath "w") nil))
    if(!port then
      printf("[Virtuoso Agent] ERROR: unable to open context file for write: %s\n" tmpPath)
      nil
    else
      fprintf(port "{\n")
      fprintf(port "  \"schema\": \"eda.context-ref/v1\",\n")
      fprintf(port "  \"id\": %s,\n" VAB_JsonString(cid))
      fprintf(port "  \"uri\": %s,\n" VAB_JsonString(uri))
      fprintf(port "  \"label\": %s,\n" VAB_JsonString(label))
      fprintf(port "  \"markdown\": %s,\n" VAB_JsonString(markdown))
      fprintf(port "  \"eda\": %s,\n" VAB_JsonString(edaTag))
      fprintf(port "  \"eda_version\": %s,\n" VAB_JsonString(edaVer))
      fprintf(port "  \"hostname\": %s,\n" VAB_JsonString(host))
      fprintf(port "  \"captured_at\": %s,\n" VAB_JsonString(VAB_UtcNow()))
      fprintf(port "  \"scope\": %s,\n" VAB_JsonString(scope))
      fprintf(port "  \"workspace_or_project\": %s,\n" VAB_JsonString(wsPath))
      fprintf(port "  \"design_or_cellview\": %s,\n" VAB_JsonString(designStr))
      fprintf(port "  \"editor\": %s,\n" VAB_JsonString(editor))
      fprintf(port "  \"session\": {\n")
      fprintf(port "    %s\n" buildString(sessionParts ",\n    "))
      fprintf(port "  },\n")
      fprintf(port "  \"selection\": [%s],\n" buildString(itemJsonList ", "))
      when(effTotal > 0
        fprintf(port "  \"total_selected\": %d,\n" effTotal)
      )
      fprintf(port "  \"branch_items\": [],\n")
      fprintf(port "  \"bbox_uu\": %s,\n" VAB_BBoxJson(unionBox))
      fprintf(port "  \"revision\": {\n")
      fprintf(port "    %s\n" buildString(revParts ",\n    "))
      fprintf(port "  }\n")
      fprintf(port "}\n")
      errset(drain(port) nil)
      close(port)
      errset(system(sprintf(nil "chmod 600 %s 2>/dev/null" VAB_ShQuote(tmpPath))) nil)
      renamed = car(errset(renameFile(tmpPath finalPath) nil))
      if(!renamed then
        errset(deleteFile(tmpPath) nil)
        printf("[Virtuoso Agent] ERROR: failed to commit context file: %s\n" finalPath)
        nil
      else
        VAB_PruneContexts(ctxDir)
        clipOk = VAB_PushClipboard(copyText label uri)
        if(clipOk then
          printf("[Virtuoso Agent] Copied context: %s -> %s\n" uri finalPath)
        else
          printf("[Virtuoso Agent] Saved context: %s -> %s (WARNING: clipboard write failed; link: %s)\n"
            uri finalPath copyText)
        )
        cid
      )
    )
  )
)

; ----------------------------------------------------------------------------
; Selection & Cellview Introspection (DFII, Maestro, ViVA, Library Manager)
; ----------------------------------------------------------------------------
procedure(VAB_SafeStr(val)
  cond(
    (!val nil)
    (stringp(val) val)
    (symbolp(val) symbolToString(val))
    (numberp(val) sprintf(nil "%g" float(val)))
    (t sprintf(nil "%L" val))
  )
)

procedure(VAB_BBoxNums(bBox)
  when(listp(bBox) && length(bBox) == 2 && listp(car(bBox)) && listp(cadr(bBox))
    let((ll ur)
      ll = car(bBox)
      ur = cadr(bBox)
      when(numberp(car(ll)) && numberp(cadr(ll)) && numberp(car(ur)) && numberp(cadr(ur))
        list(float(car(ll)) float(cadr(ll)) float(car(ur)) float(cadr(ur)))
      )
    )
  )
)

procedure(VAB_BBoxJson(nums)
  if(nums then
    sprintf(nil "[%.6g, %.6g, %.6g, %.6g]"
      nth(0 nums) nth(1 nums) nth(2 nums) nth(3 nums)
    )
  else
    "null"
  )
)

procedure(VAB_SelectionItem(obj idx @optional (hierPath nil))
  let((name kind comp layer purpose net bbox lpp
       masterLib masterCell masterView viaDef termName mRows mCols baseComp)
    kind = or(VAB_NonEmptyStr(car(errset(obj~>objType nil))) "object")
    viaDef = VAB_NonEmptyStr(car(errset(obj~>viaHeader~>viaDefName nil)))
    termName = or(
      VAB_NonEmptyStr(car(errset(obj~>term~>name nil)))
      VAB_NonEmptyStr(car(errset(obj~>pin~>term~>name nil)))
      VAB_NonEmptyStr(car(errset(obj~>pin~>name nil)))
    )
    name = or(
      VAB_NonEmptyStr(car(errset(obj~>name nil)))
      termName
      VAB_NonEmptyStr(car(errset(obj~>net~>name nil)))
      VAB_NonEmptyStr(car(errset(obj~>theLabel nil)))
      viaDef
      sprintf(nil "obj_%d" idx)
    )
    masterLib = or(
      VAB_NonEmptyStr(car(errset(obj~>libName nil)))
      VAB_NonEmptyStr(car(errset(obj~>master~>libName nil)))
    )
    masterCell = or(
      VAB_NonEmptyStr(car(errset(obj~>cellName nil)))
      VAB_NonEmptyStr(car(errset(obj~>master~>cellName nil)))
    )
    masterView = or(
      VAB_NonEmptyStr(car(errset(obj~>viewName nil)))
      VAB_NonEmptyStr(car(errset(obj~>master~>viewName nil)))
    )
    mRows = car(errset(obj~>rows nil))
    mCols = car(errset(obj~>columns nil))
    baseComp = when(masterCell
      if(masterLib && masterView
        sprintf(nil "%s:%s:%s" masterLib masterCell masterView)
        masterCell
      )
    )
    comp = cond(
      (baseComp && kind == "mosaic" && numberp(mRows) && numberp(mCols)
        sprintf(nil "%s[%dx%d]" baseComp fix(mRows) fix(mCols))
      )
      (baseComp baseComp)
      (viaDef viaDef)
      (t nil)
    )
    lpp = car(errset(obj~>lpp nil))
    layer = when(listp(lpp) && car(lpp) VAB_NonEmptyStr(car(lpp)))
    purpose = when(listp(lpp) && cadr(lpp) VAB_NonEmptyStr(cadr(lpp)))
    net = or(
      VAB_NonEmptyStr(car(errset(obj~>net~>name nil)))
      VAB_NonEmptyStr(car(errset(obj~>term~>net~>name nil)))
      VAB_NonEmptyStr(car(errset(obj~>pin~>net~>name nil)))
    )
    bbox = VAB_BBoxNums(car(errset(obj~>bBox nil)))
    list(name kind comp layer net bbox purpose VAB_NonEmptyStr(hierPath))
  )
)

procedure(VAB_MakeSelectionItem(
  name kind
  @optional (comp nil) (layer nil) (net nil) (bbox nil) (purpose nil) (hier nil)
)
  list(name kind comp layer net bbox purpose hier)
)

procedure(VAB_SelectionItemJson(item)
  let((name kind comp layer net bbox purpose hier parts)
    name = nth(0 item)
    kind = nth(1 item)
    comp = nth(2 item)
    layer = nth(3 item)
    net = nth(4 item)
    bbox = nth(5 item)
    purpose = when(length(item) >= 7 nth(6 item))
    hier = when(length(item) >= 8 nth(7 item))
    parts = list(
      sprintf(nil "\"name\": %s" VAB_JsonString(name))
      sprintf(nil "\"kind\": %s" VAB_JsonString(kind))
    )
    when(comp
      parts = append(parts list(sprintf(nil "\"component\": %s" VAB_JsonString(comp))))
    )
    when(layer
      parts = append(parts list(sprintf(nil "\"layer\": %s" VAB_JsonString(layer))))
    )
    when(purpose
      parts = append(parts list(sprintf(nil "\"purpose\": %s" VAB_JsonString(purpose))))
    )
    when(net
      parts = append(parts list(sprintf(nil "\"net\": %s" VAB_JsonString(net))))
    )
    when(hier
      parts = append(parts list(sprintf(nil "\"hier_path\": %s" VAB_JsonString(hier))))
    )
    when(bbox
      parts = append(parts list(sprintf(nil "\"bbox_uu\": %s" VAB_BBoxJson(bbox))))
    )
    sprintf(nil "{%s}" buildString(parts ", "))
  )
)

procedure(VAB_UnionBBox(items fallbackBox)
  let((minX minY maxX maxY b)
    foreach(item items
      b = nth(5 item)
      when(b
        if(!minX then
          minX = nth(0 b)
          minY = nth(1 b)
          maxX = nth(2 b)
          maxY = nth(3 b)
        else
          when(nth(0 b) < minX minX = nth(0 b))
          when(nth(1 b) < minY minY = nth(1 b))
          when(nth(2 b) > maxX maxX = nth(2 b))
          when(nth(3 b) > maxY maxY = nth(3 b))
        )
      )
    )
    if(minX then list(minX minY maxX maxY) else VAB_BBoxNums(fallbackBox))
  )
)

procedure(VAB_EditorFromApp(appType viewName @optional (cvType nil))
  let((lowApp lowView lowCvType)
    lowApp = if(stringp(appType) lowerCase(appType) "")
    lowView = if(stringp(viewName) lowerCase(viewName) "")
    lowCvType = if(stringp(cvType) lowerCase(cvType) "")
    cond(
      (index(lowCvType "masklayout") "layout")
      (index(lowCvType "symbol") "symbol")
      (index(lowCvType "maestro") || index(lowCvType "adexl") "maestro")
      (index(lowCvType "schematic") "schematic")
      (index(lowApp "ade") || index(lowApp "maestro") || lowView == "maestro" "maestro")
      (index(lowApp "viva") || index(lowApp "wave") || index(lowApp "calculator") || index(lowApp "browser") "viva")
      (index(lowApp "layout") || index(lowApp "vls-") || index(lowApp "xl") || index(lowView "layout") "layout")
      (index(lowApp "symbol") || index(lowView "symbol") "symbol")
      (t "schematic")
    )
  )
)

procedure(VAB_SelectionSummaryLabel(items @optional (totalCount nil))
  let((n effN names)
    n = length(items)
    effN = if(fixp(totalCount) && totalCount > n totalCount n)
    cond(
      (n == 0 "")
      (effN <= 3 && n == effN
        names = foreach(mapcar it items car(it))
        buildString(names ",")
      )
      (n >= 2
        sprintf(nil "%s,%s +%d" car(nth(0 items)) car(nth(1 items)) effN - 2)
      )
      (t
        sprintf(nil "%s +%d" car(nth(0 items)) effN - 1)
      )
    )
  )
)

procedure(VAB_IsVivaWindow(win appType)
  let((lowApp isPlot)
    lowApp = if(stringp(appType) lowerCase(appType) "")
    isPlot = when(win && isCallable('awvIsPlotWindow)
      car(errset(awvIsPlotWindow(win) nil))
    )
    or(
      isPlot
      index(lowApp "viva")
      index(lowApp "waveform")
      index(lowApp "calculator")
      index(lowApp "results browser")
      index(lowApp "browser")
    )
  )
)

procedure(VAB_DetectVivaSurface(win appType)
  let((lowApp)
    lowApp = if(stringp(appType) lowerCase(appType) "")
    cond(
      (index(lowApp "calculator") "vivaCalculator")
      (or(index(lowApp "results browser") index(lowApp "browser")) "vivaBrowser")
      (t "vivaGraph")
    )
  )
)

procedure(VAB_IsOpaqueWaveName(nameStr)
  when(stringp(nameStr)
    or(
      index(nameStr "srrWave:") == 1
      index(nameStr "drWave:") == 1
      index(nameStr "stdobj@") == 1
    )
  )
)

procedure(VAB_ExtractWaveName(w)
  let((cand yVec)
    cand = nil
    foreach(val list(
      car(errset(w~>waveName nil))
      car(errset(w~>name nil))
      car(errset(w~>expression nil))
      car(errset(w->name nil))
      car(errset(w->expression nil))
    )
      when(!cand
        let((s)
          s = VAB_NonEmptyStr(val)
          when(s && !VAB_IsOpaqueWaveName(s)
            cand = s
          )
        )
      )
    )
    when(!cand && isCallable('drGetWaveformYVec)
      yVec = car(errset(drGetWaveformYVec(w) nil))
      when(yVec
        foreach(val list(
          car(errset(yVec~>expression nil))
          car(errset(yVec~>name nil))
          car(errset(yVec->expression nil))
          car(errset(yVec->name nil))
        )
          when(!cand
            let((s)
              s = VAB_NonEmptyStr(val)
              when(s && !VAB_IsOpaqueWaveName(s)
                cand = s
              )
            )
          )
        )
      )
    )
    cand
  )
)

procedure(VAB_GetVivaSelectionSnapshot(win)
  let((items subWin waveInfo waveNames waves stripNum markers xMarkers yMarkers
       sigs seenMarkers idx wCount)
    items = '()
    idx = 0
    subWin = when(win && isCallable('awvGetCurrentSubwindow)
      car(errset(awvGetCurrentSubwindow(win) nil))
    )
    waveInfo = when(win && isCallable('awvGetWaveNameList)
      if(subWin
        car(errset(awvGetWaveNameList(win ?subwindow subWin) nil))
        car(errset(awvGetWaveNameList(win) nil))
      )
    )
    waveNames = when(listp(waveInfo) && listp(cadr(waveInfo)) cadr(waveInfo))

    when(win && isCallable('awvGetSelectedTraceWaveforms)
      waves = if(subWin
        car(errset(awvGetSelectedTraceWaveforms(win ?subwindow subWin) nil))
        car(errset(awvGetSelectedTraceWaveforms(win) nil))
      )
      stripNum = if(isCallable('awvGetStripNumberOfSelectedTrace)
        car(errset(awvGetStripNumberOfSelectedTrace(win) nil))
        nil
      )
      when(listp(waves)
        wCount = length(waves)
        let((wIdx)
          wIdx = 0
          foreach(w waves
            when(idx < 50
              let((wName fallbackName)
                wName = VAB_ExtractWaveName(w)
                when(!wName && listp(waveNames) &&
                     (wCount == length(waveNames) || length(waveNames) == 1)
                  fallbackName = VAB_NonEmptyStr(nth(wIdx waveNames))
                  when(fallbackName && !VAB_IsOpaqueWaveName(fallbackName)
                    wName = fallbackName
                  )
                )
                wIdx = wIdx + 1
                idx = idx + 1
                wName = or(wName sprintf(nil "trace_%d" idx))
                items = append(items list(VAB_MakeSelectionItem(
                  wName "trace" nil nil (if stripNum sprintf(nil "strip:%L" stripNum) nil)
                )))
              )
            )
          )
        )
      )
    )
    ; If no individual traces are selected, expose human-readable wave names in current subwindow.
    when(idx == 0 && listp(waveNames)
      foreach(wn waveNames
        when(idx < 50
          let((cleanWn)
            cleanWn = VAB_NonEmptyStr(wn)
            when(cleanWn && !VAB_IsOpaqueWaveName(cleanWn)
              idx = idx + 1
              items = append(items list(VAB_MakeSelectionItem(cleanWn "trace")))
            )
          )
        )
      )
    )

    seenMarkers = makeTable("vabVivaMarkers" nil)
    when(win && isCallable('_vivaGetSelectedMarker)
      markers = car(errset(_vivaGetSelectedMarker(win) nil))
      when(listp(markers)
        foreach(m markers
          when(idx < 50
            let((mName)
              mName = or(VAB_NonEmptyStr(m) sprintf(nil "marker_%d" idx + 1))
              unless(seenMarkers[mName]
                seenMarkers[mName] = t
                idx = idx + 1
                items = append(items list(VAB_MakeSelectionItem(mName "marker")))
              )
            )
          )
        )
      )
    )
    when(win && isCallable('awvGetXMarkerNames)
      xMarkers = if(subWin
        car(errset(awvGetXMarkerNames(win ?subwindow subWin) nil))
        car(errset(awvGetXMarkerNames(win) nil))
      )
      when(listp(xMarkers)
        foreach(m xMarkers
          when(idx < 50
            let((mName)
              mName = VAB_NonEmptyStr(m)
              when(mName && !seenMarkers[mName]
                seenMarkers[mName] = t
                idx = idx + 1
                items = append(items list(VAB_MakeSelectionItem(mName "marker")))
              )
            )
          )
        )
      )
    )
    when(win && isCallable('awvGetYMarkerNames)
      yMarkers = if(subWin
        car(errset(awvGetYMarkerNames(win ?subwindow subWin) nil))
        car(errset(awvGetYMarkerNames(win) nil))
      )
      when(listp(yMarkers)
        foreach(m yMarkers
          when(idx < 50
            let((mName)
              mName = VAB_NonEmptyStr(m)
              when(mName && !seenMarkers[mName]
                seenMarkers[mName] = t
                idx = idx + 1
                items = append(items list(VAB_MakeSelectionItem(mName "marker")))
              )
            )
          )
        )
      )
    )
    when(isCallable('_rdbGetSelectedResultsSignals)
      sigs = or(
        when(win car(errset(_rdbGetSelectedResultsSignals(win) nil)))
        car(errset(_rdbGetSelectedResultsSignals() nil))
      )
      when(listp(sigs)
        foreach(s sigs
          when(idx < 50
            let((sName)
              sName = or(VAB_NonEmptyStr(s) sprintf(nil "signal_%d" idx + 1))
              idx = idx + 1
              items = append(items list(VAB_MakeSelectionItem(sName "signal")))
            )
          )
        )
      )
    )
    items
  )
)

procedure(VAB_CopyVivaContext(@optional (surface "viva") (scopeOverride nil))
  ; Dedicated ViVA capture entry point so vivaBrowser / vivaCalculator never fall
  ; through to a background schematic/layout window when hiGetCurrentWindow() differs.
  let((win appType vivaWin items wsPath designStr shortDesign buf sigs idx)
    win = car(errset(hiGetCurrentWindow() nil))
    appType = when(win car(errset(hiGetAppType(win) nil)))
    wsPath = or(getWorkingDir() "")
    items = '()
    cond(
      (surface == "vivaCalculator"
        when(isCallable('calGetBuffer)
          buf = VAB_NonEmptyStr(car(errset(calGetBuffer() nil)))
          when(buf
            items = list(VAB_MakeSelectionItem(buf "expression"))
          )
        )
        designStr = "ViVA Calculator"
        shortDesign = "ViVA:Calculator"
      )
      (surface == "vivaBrowser"
        idx = 0
        when(isCallable('_rdbGetSelectedResultsSignals)
          sigs = or(
            when(win && VAB_IsVivaWindow(win appType)
              car(errset(_rdbGetSelectedResultsSignals(win) nil))
            )
            car(errset(_rdbGetSelectedResultsSignals() nil))
          )
          when(listp(sigs)
            foreach(s sigs
              when(idx < 50
                idx = idx + 1
                items = append(items list(VAB_MakeSelectionItem(
                  or(VAB_NonEmptyStr(s) sprintf(nil "signal_%d" idx)) "signal"
                )))
              )
            )
          )
        )
        designStr = "ViVA Results Browser"
        shortDesign = "ViVA:Browser"
      )
      (t
        vivaWin = cond(
          (win && VAB_IsVivaWindow(win appType) win)
          (isCallable('awvGetCurrentWindow) car(errset(awvGetCurrentWindow() nil)))
          (t nil)
        )
        items = if(vivaWin VAB_GetVivaSelectionSnapshot(vivaWin) '())
        designStr = or(
          when(vivaWin VAB_NonEmptyStr(car(errset(hiGetWindowName(vivaWin) nil))))
          "ViVA"
        )
        shortDesign = designStr
      )
    )
    VAB_WriteContextJson(
      "virtuoso"
      "viva"
      or(scopeOverride if(items "selection" "dds"))
      wsPath
      designStr
      shortDesign
      items
      nil
      "false"
      stringToTime(getCurrentTime())
      nil
      list(list("viva_surface" surface))
    )
  )
)

procedure(VAB_ResolveMaestroSessionName(sessOrObj)
  let((cand win)
    cand = cond(
      (stringp(sessOrObj) && strlen(sessOrObj) > 0 sessOrObj)
      (sessOrObj
        or(
          VAB_NonEmptyStr(car(errset(sessOrObj->axlsession nil)))
          VAB_NonEmptyStr(car(errset(sessOrObj~>axlsession nil)))
          VAB_NonEmptyStr(car(errset(sessOrObj->session nil)))
          VAB_NonEmptyStr(car(errset(sessOrObj~>session nil)))
          VAB_NonEmptyStr(car(errset(sessOrObj->name nil)))
          VAB_NonEmptyStr(car(errset(sessOrObj~>name nil)))
          when(isCallable('asiGetSessionName)
            VAB_NonEmptyStr(car(errset(asiGetSessionName(sessOrObj) nil)))
          )
        )
      )
      (t nil)
    )
    unless(cand
      win = car(errset(hiGetCurrentWindow() nil))
      when(win
        cand = or(
          VAB_NonEmptyStr(car(errset(axlGetWindowSession(win) nil)))
          VAB_NonEmptyStr(car(errset(win~>davSession nil)))
        )
      )
    )
    cand
  )
)

procedure(VAB_CopyMaestroContext(maeSess @optional (historySDB nil) (extraItems nil) (scopeOverride nil))
  let((sessName sdb items cv lib cell view ddId viewDir setupDir sdbPath wsPath
       designStr shortDesign histHandle histName histRes ckpt cellsDetails
       tests corners enabledTests)
    sessName = VAB_ResolveMaestroSessionName(maeSess)
    sdb = when(sessName && isCallable('axlGetMainSetupDB)
      car(errset(axlGetMainSetupDB(sessName) nil))
    )
    ; Resolve LCV via official IC6.1.8/IC25.1 session APIs (never nonexistent axlGetWindowCellView).
    lib = or(
      when(sessName && isCallable('axlGetSessionLibName)
        VAB_NonEmptyStr(car(errset(axlGetSessionLibName(sessName) nil)))
      )
      when(sdb && isCallable('axlGetSessionLibName)
        VAB_NonEmptyStr(car(errset(axlGetSessionLibName(sdb) nil)))
      )
    )
    cell = or(
      when(sessName && isCallable('axlGetSessionCellName)
        VAB_NonEmptyStr(car(errset(axlGetSessionCellName(sessName) nil)))
      )
      when(sdb && isCallable('axlGetSessionCellName)
        VAB_NonEmptyStr(car(errset(axlGetSessionCellName(sdb) nil)))
      )
    )
    view = or(
      when(sessName && isCallable('axlGetSessionViewName)
        VAB_NonEmptyStr(car(errset(axlGetSessionViewName(sessName) nil)))
      )
      when(sdb && isCallable('axlGetSessionViewName)
        VAB_NonEmptyStr(car(errset(axlGetSessionViewName(sdb) nil)))
      )
    )
    unless(lib && cell && view
      let((win winSess)
        win = car(errset(hiGetCurrentWindow() nil))
        winSess = when(win
          or(
            VAB_NonEmptyStr(car(errset(axlGetWindowSession(win) nil)))
            VAB_NonEmptyStr(car(errset(win~>davSession nil)))
          )
        )
        when(win && (!sessName || winSess == sessName)
          cv = car(errset(geGetWindowCellView(win) nil))
          when(cv
            unless(lib lib = VAB_NonEmptyStr(car(errset(cv~>libName nil))))
            unless(cell cell = VAB_NonEmptyStr(car(errset(cv~>cellName nil))))
            unless(view view = VAB_NonEmptyStr(car(errset(cv~>viewName nil))))
          )
        )
      )
    )
    ddId = when(lib && cell && view car(errset(ddGetObj(lib cell view) nil)))
    viewDir = when(ddId VAB_NonEmptyStr(car(errset(ddGetObjReadPath(ddId) nil))))
    setupDir = when(sdb && isCallable('axlGetSetupDBDir)
      VAB_NonEmptyStr(car(errset(axlGetSetupDBDir(sdb) nil)))
    )
    sdbPath = VAB_ResolvePrimaryViewFile(or(viewDir setupDir) or(view "maestro"))
    wsPath = or(viewDir setupDir sdbPath getWorkingDir() "")
    designStr = cond(
      (lib && cell && view sprintf(nil "%s:%s:%s" lib cell view))
      (sessName sprintf(nil "maestro:%s" sessName))
      (t "maestro")
    )
    shortDesign = cond(
      (cell sprintf(nil "%s:%s" cell or(view "maestro")))
      (sessName sessName)
      (t "maestro")
    )

    items = if(listp(extraItems) extraItems '())
    if(historySDB then
      ; Explicit History right-click: put the clicked history FIRST and inspect ONLY
      ; its checkpoint/results (do NOT prepend stale Results-view cells or active mainSetupDB).
      histHandle = cond(
        (stringp(historySDB) && sdb && isCallable('axlGetHistoryEntry)
          or(car(errset(axlGetHistoryEntry(sdb historySDB) nil)) historySDB)
        )
        (t historySDB)
      )
      histName = cond(
        (stringp(historySDB) && strlen(historySDB) > 0 historySDB)
        (histHandle && isCallable('axlGetHistoryName)
          VAB_NonEmptyStr(car(errset(axlGetHistoryName(histHandle) nil)))
        )
        (t nil)
      )
      histRes = when(histHandle && !stringp(histHandle) && isCallable('axlGetHistoryResults)
        VAB_NonEmptyStr(car(errset(axlGetHistoryResults(histHandle) nil)))
      )
      when(histName
        items = cons(VAB_MakeSelectionItem(histName "history" histRes) items)
      )
      ckpt = when(histHandle && !stringp(histHandle) && isCallable('axlGetHistoryCheckpoint)
        car(errset(axlGetHistoryCheckpoint(histHandle) nil))
      )
      when(ckpt && isCallable('axlGetTests)
        tests = car(errset(axlGetTests(ckpt) nil))
        when(listp(tests) && listp(cadr(tests))
          foreach(tname cadr(tests)
            when(length(items) < 50
              let((th en cleanT)
                cleanT = VAB_NonEmptyStr(tname)
                th = when(cleanT && isCallable('axlGetTest) car(errset(axlGetTest(ckpt cleanT) nil)))
                en = if(th && isCallable('axlGetEnabled)
                  car(errset(axlGetEnabled(th) nil))
                  t
                )
                when(cleanT && en
                  items = append(items list(VAB_MakeSelectionItem(cleanT "test")))
                )
              )
            )
          )
        )
      )
      when(ckpt && isCallable('axlGetCorners)
        corners = car(errset(axlGetCorners(ckpt) nil))
        when(listp(corners) && listp(cadr(corners))
          foreach(cname cadr(corners)
            when(length(items) < 50
              let((ch en cleanC)
                cleanC = VAB_NonEmptyStr(cname)
                ch = when(cleanC && isCallable('axlGetCorner) car(errset(axlGetCorner(ckpt cleanC) nil)))
                en = if(ch && isCallable('axlGetEnabled)
                  car(errset(axlGetEnabled(ch) nil))
                  t
                )
                when(cleanC && en
                  items = append(items list(VAB_MakeSelectionItem(cleanC "corner")))
                )
              )
            )
          )
        )
      )
    else
      ; Results right-click / Maestro banner / bindkey: capture selected results cells,
      ; current history, and active setup tests/corners/vars/outputs.
      when(sessName && isCallable('maeGetResultsViewSelectedCellsDetails)
        cellsDetails = car(errset(maeGetResultsViewSelectedCellsDetails(sessName) nil))
        when(listp(cellsDetails)
          foreach(row cellsDetails
            when(listp(row)
              let((pt tn oname)
                pt = VAB_NonEmptyStr(nth(0 row))
                tn = VAB_NonEmptyStr(nth(1 row))
                oname = VAB_NonEmptyStr(nth(2 row))
                when(oname || tn
                  items = append(items list(VAB_MakeSelectionItem(
                    or(oname tn "result") "result_cell" tn nil pt
                  )))
                )
              )
            )
          )
        )
      )

      histHandle = when(sessName && isCallable('axlGetCurrentHistory)
        car(errset(axlGetCurrentHistory(sessName) nil))
      )
      histName = when(histHandle && isCallable('axlGetHistoryName)
        VAB_NonEmptyStr(car(errset(axlGetHistoryName(histHandle) nil)))
      )
      when(histName
        items = append(items list(VAB_MakeSelectionItem(histName "history")))
      )

      enabledTests = '()
      when(sdb && isCallable('axlGetTests)
        tests = car(errset(axlGetTests(sdb) nil))
        when(listp(tests) && listp(cadr(tests))
          foreach(tname cadr(tests)
            when(length(items) < 50
              let((th en cleanT)
                cleanT = VAB_NonEmptyStr(tname)
                th = when(cleanT && isCallable('axlGetTest) car(errset(axlGetTest(sdb cleanT) nil)))
                en = if(th && isCallable('axlGetEnabled)
                  car(errset(axlGetEnabled(th) nil))
                  t
                )
                when(cleanT && en
                  enabledTests = append(enabledTests list(cleanT))
                  items = append(items list(VAB_MakeSelectionItem(cleanT "test")))
                )
              )
            )
          )
        )
      )
      when(sdb && isCallable('axlGetCorners)
        corners = car(errset(axlGetCorners(sdb) nil))
        when(listp(corners) && listp(cadr(corners))
          foreach(cname cadr(corners)
            when(length(items) < 50
              let((ch en cleanC)
                cleanC = VAB_NonEmptyStr(cname)
                ch = when(cleanC && isCallable('axlGetCorner) car(errset(axlGetCorner(sdb cleanC) nil)))
                en = if(ch && isCallable('axlGetEnabled)
                  car(errset(axlGetEnabled(ch) nil))
                  t
                )
                when(cleanC && en
                  items = append(items list(VAB_MakeSelectionItem(cleanC "corner")))
                )
              )
            )
          )
        )
      )
      when(sdb && isCallable('axlGetVars)
        let((vars)
          vars = car(errset(axlGetVars(sdb) nil))
          when(listp(vars) && listp(cadr(vars))
            foreach(vname cadr(vars)
              when(length(items) < 50
                let((vh en cleanV)
                  cleanV = VAB_NonEmptyStr(vname)
                  vh = when(cleanV && isCallable('axlGetVar) car(errset(axlGetVar(sdb cleanV) nil)))
                  en = if(vh && isCallable('axlGetEnabled)
                    car(errset(axlGetEnabled(vh) nil))
                    t
                  )
                  when(cleanV && en
                    items = append(items list(VAB_MakeSelectionItem(cleanV "var")))
                  )
                )
              )
            )
          )
        )
      )
      when(sessName && enabledTests && isCallable('maeGetTestOutputs)
        foreach(tname enabledTests
          when(length(items) < 50
            let((outs)
              outs = car(errset(maeGetTestOutputs(tname ?session sessName) nil))
              when(listp(outs)
                foreach(outObj outs
                  when(length(items) < 50
                    let((oname)
                      oname = cond(
                        (stringp(outObj) VAB_NonEmptyStr(outObj))
                        (t or(
                          VAB_NonEmptyStr(car(errset(outObj->name nil)))
                          VAB_NonEmptyStr(car(errset(outObj->expression nil)))
                          VAB_NonEmptyStr(car(errset(outObj->signal nil)))
                        ))
                      )
                      when(oname
                        items = append(items list(VAB_MakeSelectionItem(oname "output" tname)))
                      )
                    )
                  )
                )
              )
            )
          )
        )
      )
    )

    let((modified mtime)
      modified = if(sessName && isCallable('maeIsSetupModified) &&
                    car(errset(maeIsSetupModified(?session sessName) nil))
        then "true" else "false"
      )
      mtime = if(sdbPath && (isFile(sdbPath) || isDir(sdbPath))
        fileTimeModified(sdbPath)
        stringToTime(getCurrentTime())
      )
      VAB_WriteContextJson(
        "maestro"
        "maestro"
        or(scopeOverride if(items "selection" "design"))
        wsPath
        designStr
        shortDesign
        items
        nil
        modified
        mtime
        sdbPath
        when(sessName list(list("maestro_session" sessName)))
      )
    )
  )
)

procedure(VAB_CopyMaestroHistoryCB(axlSession historySDB)
  VAB_CopyMaestroContext(axlSession historySDB nil "selection")
)

procedure(VAB_CopyMaestroResultCB(adeSession)
  VAB_CopyMaestroContext(adeSession nil nil "selection")
)

procedure(VabLibMgrCopyCB(menuName lib cell view file cat)
  let((nLib nCell nView nFile nCat items wsPath designStr shortDesign
       mtime editor ddObj objPath mtimePath)
    ; Library Manager passes "" (truthy in SKILL!) for unselected columns.
    nLib = VAB_NonEmptyStr(lib)
    nCell = VAB_NonEmptyStr(cell)
    nView = VAB_NonEmptyStr(view)
    nFile = VAB_NonEmptyStr(file)
    nCat = VAB_NonEmptyStr(cat)

    items = '()
    when(nFile
      items = append(items list(VAB_MakeSelectionItem(nFile "file")))
    )
    when(nCat
      items = append(items list(VAB_MakeSelectionItem(nCat "category")))
    )
    ddObj = cond(
      (nLib && nCell && nView && nFile
        or(
          car(errset(ddGetObj(nLib nCell nView nFile) nil))
          car(errset(ddGetObj(nLib nCell nView) nil))
        )
      )
      (nLib && nCell && nView car(errset(ddGetObj(nLib nCell nView) nil)))
      (nLib && nCell car(errset(ddGetObj(nLib nCell) nil)))
      (nLib car(errset(ddGetObj(nLib) nil)))
      (t nil)
    )
    objPath = when(ddObj VAB_NonEmptyStr(car(errset(ddGetObjReadPath(ddObj) nil))))
    wsPath = or(objPath getWorkingDir() "")
    designStr = cond(
      (nLib && nCell && nView sprintf(nil "%s:%s:%s" nLib nCell nView))
      (nLib && nCell sprintf(nil "%s:%s" nLib nCell))
      (nLib nLib)
      (t "LibraryManager")
    )
    shortDesign = cond(
      (nCell && nView sprintf(nil "%s:%s" nCell nView))
      (nCell nCell)
      (nLib nLib)
      (t "LibMgr")
    )
    editor = if(nView then VAB_EditorFromApp(nil nView) else "library")
    mtimePath = if(nView || nFile
      VAB_ResolvePrimaryViewFile(objPath nView)
      objPath
    )
    mtime = if(mtimePath && (isFile(mtimePath) || isDir(mtimePath))
      fileTimeModified(mtimePath)
      stringToTime(getCurrentTime())
    )
    VAB_WriteContextJson(
      "virtuoso"
      editor
      "design"
      wsPath
      designStr
      shortDesign
      items
      nil
      "false"
      mtime
      mtimePath
    )
  )
)

procedure(VAB_FormatObjHierPath(pathList)
  when(listp(pathList) && pathList
    let((segs)
      segs = '()
      foreach(step pathList
        let((instObj row col instName)
          instObj = if(listp(step) car(step) step)
          instName = VAB_NonEmptyStr(car(errset(instObj~>name nil)))
          when(instName
            row = when(listp(step) && length(step) >= 3 nth(2 step))
            col = when(listp(step) && length(step) >= 4 nth(3 step))
            if(numberp(row) && numberp(col) && (row > 0 || col > 0) then
              segs = append(segs list(sprintf(nil "%s[%d,%d]" instName fix(row) fix(col))))
            else
              segs = append(segs list(instName))
            )
          )
        )
      )
      when(segs buildString(segs "/"))
    )
  )
)

procedure(VAB_ObjBelongsToCellView(obj cv)
  when(cv && dbobjectp(obj)
    let((objCv cvLib cvCell cvView oLib oCell oView)
      objCv = car(errset(obj~>cellView nil))
      cond(
        (!objCv nil)
        (objCv == cv t)
        (t
          cvLib = VAB_NonEmptyStr(car(errset(cv~>libName nil)))
          cvCell = VAB_NonEmptyStr(car(errset(cv~>cellName nil)))
          cvView = VAB_NonEmptyStr(car(errset(cv~>viewName nil)))
          oLib = VAB_NonEmptyStr(car(errset(objCv~>libName nil)))
          oCell = VAB_NonEmptyStr(car(errset(objCv~>cellName nil)))
          oView = VAB_NonEmptyStr(car(errset(objCv~>viewName nil)))
          cvLib && cvCell && cvView && oLib == cvLib && oCell == cvCell && oView == cvView
        )
      )
    )
  )
)

procedure(VAB_HierEntryBelongsToCellView(entry cv)
  cond(
    (!cv nil)
    (dbobjectp(entry)
      VAB_ObjBelongsToCellView(entry cv)
    )
    (listp(entry) && dbobjectp(car(entry))
      let((hPathList firstStep rootInst)
        hPathList = cadr(entry)
        firstStep = when(listp(hPathList) && hPathList car(hPathList))
        rootInst = when(firstStep if(listp(firstStep) car(firstStep) firstStep))
        if(dbobjectp(rootInst)
          VAB_ObjBelongsToCellView(rootInst cv)
          VAB_ObjBelongsToCellView(car(entry) cv)
        )
      )
    )
    (t nil)
  )
)

procedure(VAB_CollectHierSelectionItems(win cv)
  ; Collect hierarchical selection from geGetObjectSelectedSet / hsmGetSelectedSet
  ; (used by Navigator right-click and as fallback when flat geGetSelSet is empty).
  let((items total idx objSel hRes hsmRaw hsmSel)
    items = '()
    total = 0
    idx = 0
    when(cv && isCallable('geGetObjectSelectedSet)
      objSel = car(errset(geGetObjectSelectedSet(cv) nil))
      when(listp(objSel) && objSel
        total = length(objSel)
        foreach(entry objSel
          when(idx < 50
            let((obj hPath)
              obj = if(listp(entry) car(entry) entry)
              hPath = when(listp(entry) VAB_FormatObjHierPath(cadr(entry)))
              when(obj
                idx = idx + 1
                items = append(items list(VAB_SelectionItem(obj idx hPath)))
              )
            )
          )
        )
      )
    )
    when(idx == 0 && cv && isCallable('hsmGetSelectedSet)
      ; Check errset tuple directly: non-nil hRes means ?cellview succeeded (even when
      ; car(hRes) is nil for 0 selections in cv) -- never fall back to global selection.
      hRes = errset(hsmGetSelectedSet(?cellview cv) nil)
      if(hRes then
        hsmSel = car(hRes)
      else
        hsmRaw = car(errset(hsmGetSelectedSet() nil))
        when(listp(hsmRaw) && hsmRaw
          hsmSel = '()
          foreach(entry hsmRaw
            when(VAB_HierEntryBelongsToCellView(entry cv)
              hsmSel = append(hsmSel list(entry))
            )
          )
        )
      )
      when(listp(hsmSel) && hsmSel
        total = length(hsmSel)
        foreach(entry hsmSel
          when(idx < 50
            idx = idx + 1
            cond(
              (dbobjectp(entry)
                items = append(items list(VAB_SelectionItem(entry idx)))
              )
              (stringp(entry) && strlen(entry) > 0
                items = append(items list(VAB_MakeSelectionItem(entry "hier_object")))
              )
              (listp(entry) && dbobjectp(car(entry))
                items = append(items list(VAB_SelectionItem(car(entry) idx VAB_FormatObjHierPath(cadr(entry)))))
              )
              (t
                items = append(items list(VAB_MakeSelectionItem(
                  or(VAB_NonEmptyStr(entry) sprintf(nil "hier_%d" idx)) "hier_object"
                )))
              )
            )
          )
        )
      )
    )
    list(items total)
  )
)

procedure(VAB_CopyCIWContext()
  ; Dedicated CIW session context capture: never delegates to a background editor window.
  let((wsPath)
    wsPath = or(getWorkingDir() "")
    VAB_WriteContextJson(
      "virtuoso"
      "ciw"
      "workspace"
      wsPath
      "CIW"
      "CIW"
      '()
      nil
      "false"
      stringToTime(getCurrentTime())
      nil
    )
  )
)

procedure(VAB_MbCopySelectionCB(@optional (obj nil))
  VAB_CopyForAI("selection")
)

procedure(VAB_MbCopyNavCB(@optional (obj nil))
  VAB_CopyForAI("selection" t)
)

procedure(VAB_CopyForAI(@optional (scopeOverride nil) (preferHier nil))
  let((win editCv winCv cv maeSess appType sel lib cell view cvType ddId cvPath
       wsPath designStr shortDesign scope editor items idx totalSel unionBox
       modified rawMtimePath mtimePath mtime extraSess topCvStr instHier hierRes)
    win = car(errset(hiGetCurrentWindow() nil))
    ; Edit-in-Place priority: geGetEditCellView(win) FIRST so EIP captures the edited
    ; child cellview (matching geGetSelSet), recording top_cellview + inst_hier alongside.
    editCv = when(win car(errset(geGetEditCellView(win) nil)))
    winCv = when(win car(errset(geGetWindowCellView(win) nil)))
    cv = or(editCv winCv car(errset(geGetEditCellView() nil)))
    maeSess = when(win
      or(
        VAB_NonEmptyStr(car(errset(axlGetWindowSession(win) nil)))
        VAB_NonEmptyStr(car(errset(win~>davSession nil)))
      )
    )
    appType = when(win car(errset(hiGetAppType(win) nil)))

    cond(
      (maeSess
        VAB_CopyMaestroContext(maeSess nil nil scopeOverride)
      )
      (VAB_IsVivaWindow(win appType)
        VAB_CopyVivaContext(VAB_DetectVivaSurface(win appType) scopeOverride)
      )
      (!cv
        VAB_CopyCIWContext()
      )
      (t
        sel = when(win car(errset(geGetSelSet(win) nil)))
        unless(listp(sel) sel = nil)

        lib = VAB_NonEmptyStr(car(errset(cv~>libName nil)))
        cell = VAB_NonEmptyStr(car(errset(cv~>cellName nil)))
        view = VAB_NonEmptyStr(car(errset(cv~>viewName nil)))
        cvType = VAB_NonEmptyStr(car(errset(cv~>cellViewType nil)))
        ddId = car(errset(dbGetCellViewDdId(cv) nil))
        cvPath = when(ddId VAB_NonEmptyStr(car(errset(ddGetObjReadPath(ddId) nil))))
        rawMtimePath = VAB_NonEmptyStr(car(errset(cv~>fileName nil)))
        mtimePath = cond(
          (rawMtimePath && isFile(rawMtimePath) rawMtimePath)
          (cvPath VAB_ResolvePrimaryViewFile(cvPath view))
          (t rawMtimePath)
        )
        wsPath = or(cvPath getWorkingDir() "")
        designStr = cond(
          (lib && cell && view sprintf(nil "%s:%s:%s" lib cell view))
          (t "CIW")
        )
        shortDesign = cond(
          (cell
            if(view && lowerCase(view) != "schematic"
              sprintf(nil "%s:%s" cell view)
              cell
            )
          )
          (t "CIW")
        )

        extraSess = '()
        when(winCv && editCv && winCv != editCv
          let((tLib tCell tView)
            tLib = VAB_NonEmptyStr(car(errset(winCv~>libName nil)))
            tCell = VAB_NonEmptyStr(car(errset(winCv~>cellName nil)))
            tView = VAB_NonEmptyStr(car(errset(winCv~>viewName nil)))
            when(tLib && tCell && tView
              topCvStr = sprintf(nil "%s:%s:%s" tLib tCell tView)
              extraSess = append(extraSess list(list("top_cellview" topCvStr)))
            )
          )
          instHier = when(win && isCallable('geGetInstHier)
            VAB_NonEmptyStr(car(errset(geGetInstHier(win) nil)))
          )
          when(instHier
            extraSess = append(extraSess list(list("inst_hier" instHier)))
          )
          extraSess = append(extraSess list(list("edit_in_place" '__vab_true)))
        )

        items = '()
        totalSel = 0
        when(preferHier
          hierRes = VAB_CollectHierSelectionItems(win cv)
          items = car(hierRes)
          totalSel = cadr(hierRes)
        )
        when(!items && sel
          totalSel = length(sel)
          idx = 0
          foreach(obj sel
            when(idx < 50
              idx = idx + 1
              items = append(items list(VAB_SelectionItem(obj idx)))
            )
          )
        )
        when(!items && !preferHier
          hierRes = VAB_CollectHierSelectionItems(win cv)
          items = car(hierRes)
          totalSel = cadr(hierRes)
        )

        unionBox = VAB_UnionBBox(items car(errset(cv~>bBox nil)))
        scope = or(scopeOverride if(items "selection" "design"))
        editor = VAB_EditorFromApp(appType view cvType)
        modified = if(car(errset(dbIsCellViewModified(cv) nil)) then "true" else "false")
        mtime = cond(
          (mtimePath && isFile(mtimePath) fileTimeModified(mtimePath))
          (cvPath && isDir(cvPath) fileTimeModified(cvPath))
          (t stringToTime(getCurrentTime()))
        )
        VAB_WriteContextJson(
          "virtuoso"
          editor
          scope
          wsPath
          designStr
          shortDesign
          items
          unionBox
          modified
          mtime
          or(mtimePath cvPath)
          extraSess
          totalSel
        )
      )
    )
  )
)

; ----------------------------------------------------------------------------
; IPC Line-Accumulated Handlers & Unix Socket Daemon Lifecycle
; ----------------------------------------------------------------------------
procedure(VAB_TrimTrailingCR(line)
  let((n)
    n = strlen(line)
    if(n > 0 && substring(line n 1) == "\r" then
      if(n == 1 then "" else substring(line 1 n - 1))
    else
      line
    )
  )
)

procedure(VAB_IpcDataHandler(ipcId data)
  ; Accumulate chunks until '\n' so split SKILL IPC payloads are never eval'd mid-form.
  let((_VAB_ActiveIpcId nlPos line bufLen)
    _VAB_ActiveIpcId = ipcId
    VAB_IpcRxBuf = strcat(VAB_IpcRxBuf data)
    while((nlPos = nindex(VAB_IpcRxBuf "\n"))
      line = if(nlPos > 1 then substring(VAB_IpcRxBuf 1 nlPos - 1) else "")
      line = VAB_TrimTrailingCR(line)
      bufLen = strlen(VAB_IpcRxBuf)
      VAB_IpcRxBuf = if(nlPos < bufLen then substring(VAB_IpcRxBuf nlPos + 1) else "")
      when(strlen(line) > 0
        errset(evalstring(strcat("(progn " line ")")) t)
      )
    )
  )
)

procedure(VAB_Eval(evalId payload isFile)
  let((ok res text outHeader outBody targetIpc)
    targetIpc = if(boundp('_VAB_ActiveIpcId) && _VAB_ActiveIpcId
      _VAB_ActiveIpcId
      VAB_IpcHandle
    )
    if(isFile then
      _VAB_EvalResult = nil
      ok = errset(load(payload) t)
      res = _VAB_EvalResult
    else
      ok = errset(res = evalstring(strcat("(progn " payload ")")) t)
    )
    if(ok then
      text = sprintf(nil "%L" res)
      outHeader = sprintf(nil "@@VA_BEGIN:%s:OK@@\n" evalId)
      outBody = strcat(outHeader text sprintf(nil "\n@@VA_END:%s@@\n" evalId))
      ipcWriteProcess(targetIpc outBody)
    else
      text = sprintf(nil "%L" errset.errset)
      outHeader = sprintf(nil "@@VA_BEGIN:%s:ERR@@\n" evalId)
      outBody = strcat(outHeader text sprintf(nil "\n@@VA_END:%s@@\n" evalId))
      ipcWriteProcess(targetIpc outBody)
    )
  )
)

procedure(VAB_IpcErrHandler(ipcId data)
  VAB_StderrBuf = strcat(VAB_StderrBuf data)
  when(strlen(VAB_StderrBuf) > 8192
    VAB_StderrBuf = substring(VAB_StderrBuf strlen(VAB_StderrBuf) - 8191 8192)
  )
  ; Accumulate complete lines so [VA-banner] split across OS pipe chunks is parsed intact.
  VAB_StderrLineBuf = strcat(VAB_StderrLineBuf data)
  let((nlPos line bufLen sep toks)
    sep = strcat(" " buildString(list(intToChar(9))) buildString(list(intToChar(10))))
    while((nlPos = nindex(VAB_StderrLineBuf "\n"))
      line = if(nlPos > 1 then substring(VAB_StderrLineBuf 1 nlPos - 1) else "")
      line = VAB_TrimTrailingCR(line)
      bufLen = strlen(VAB_StderrLineBuf)
      VAB_StderrLineBuf = if(nlPos < bufLen then substring(VAB_StderrLineBuf nlPos + 1) else "")
      when(strlen(line) > 0
        toks = parseString(line sep)
        when(member("[VA-banner]" toks)
          foreach(tok toks
            when(strlen(tok) > 11 && substring(tok 1 11) == "daemon_pid="
              VAB_LastDaemonPid = atoi(substring(tok 12))
            )
            when(strlen(tok) > 5 && substring(tok 1 5) == "sock="
              VAB_LastSockPath = substring(tok 6)
            )
          )
          printf("[Virtuoso Agent ipc=%L] ready sock=%s daemon_pid=%L\n"
            ipcId VAB_LastSockPath VAB_LastDaemonPid)
        )
      )
    )
    when(strlen(VAB_StderrLineBuf) > 4096
      VAB_StderrLineBuf = substring(VAB_StderrLineBuf strlen(VAB_StderrLineBuf) - 4095 4096)
    )
  )
)

procedure(VAB_IpcFinishHandler(ipcId status)
  printf("[Virtuoso Agent ipc=%L] exited status=%L\n" ipcId status)
  when(status != 0 && strlen(VAB_StderrBuf) > 0
    printf("[Virtuoso Agent stderr]\n%s\n" VAB_StderrBuf)
  )
  VAB_StderrBuf = ""
  VAB_StderrLineBuf = ""
  VAB_IpcRxBuf = ""
)

procedure(VAB_StartDaemon()
  if(boundp('VAB_IpcHandle) && VAB_IpcHandle != 'unbound && ipcIsAliveProcess(VAB_IpcHandle) then
    printf("[Virtuoso Agent] Daemon already running (ipc=%L sock=%s)\n"
      VAB_IpcHandle VAB_LastSockPath)
    VAB_IpcHandle
  else
    let((pid sDir sockPath disp ver cwd cmd)
      unless(stringp(VAB_DaemonScript) && strlen(VAB_DaemonScript) > 0 && isFile(VAB_DaemonScript)
        error("VAB_DaemonScript is not set to an existing virtuoso_agent_daemon.py file")
      )
      VAB_IpcRxBuf = ""
      VAB_StderrLineBuf = ""
      pid = ipcGetPid()
      sDir = VAB_SessionsDir()
      sockPath = sprintf(nil "%s/%d.sock" sDir pid)
      VAB_LastSockPath = sockPath
      disp = or(getShellEnvVar("DISPLAY") "")
      ver = VAB_ExtractVersion()
      cwd = getWorkingDir()
      cmd = sprintf(nil
        "/usr/bin/env -u LD_LIBRARY_PATH -u LD_PRELOAD -u PYTHONPATH -u PYTHONHOME %s -I -u %s --virtuoso-pid %d --sock %s --sessions-dir %s --version %s --display %s --cwd %s"
        VAB_ShQuote(VAB_PythonExe)
        VAB_ShQuote(VAB_DaemonScript)
        pid
        VAB_ShQuote(sockPath)
        VAB_ShQuote(sDir)
        VAB_ShQuote(ver)
        VAB_ShQuote(disp)
        VAB_ShQuote(cwd)
      )
      VAB_IpcHandle = ipcBeginProcess(
        cmd "" 'VAB_IpcDataHandler 'VAB_IpcErrHandler 'VAB_IpcFinishHandler ""
      )
      VAB_IpcHandle
    )
  )
)

procedure(VAB_StopDaemon()
  if(boundp('VAB_IpcHandle) && VAB_IpcHandle != 'unbound && ipcIsAliveProcess(VAB_IpcHandle) then
    ipcKillProcess(VAB_IpcHandle)
    VAB_IpcHandle = 'unbound
    VAB_IpcRxBuf = ""
    VAB_StderrLineBuf = ""
    t
  else
    nil
  )
)

procedure(VAB_Status()
  let((alive)
    alive = (boundp('VAB_IpcHandle) && VAB_IpcHandle != 'unbound && ipcIsAliveProcess(VAB_IpcHandle))
    printf("[Virtuoso Agent] pid=%d alive=%L sock=%s daemon_pid=%L\n"
      ipcGetPid() alive VAB_LastSockPath VAB_LastDaemonPid)
    alive
  )
)

; ----------------------------------------------------------------------------
; R1 Menu, Popup, Menu Builder, Maestro, ViVA & BindKey Registration
; ----------------------------------------------------------------------------
procedure(VAB_BuildMenu(menuSym @optional (copyText "Copy for AI") (copyCallback "VAB_CopyForAI()"))
  hiCreatePulldownMenu(
    menuSym
    "EDA Agent"
    list(
      hiCreateMenuItem(
        ?name 'VAB_MenuCopyForAI
        ?itemText copyText
        ?callback copyCallback
      )
      hiCreateMenuItem(
        ?name 'VAB_MenuStatus
        ?itemText "Bridge Status"
        ?callback "VAB_Status()"
      )
    )
  )
)

procedure(VAB_MenuHasItem(menu targetSym)
  let((items found)
    items = if(isCallable('hiIsMenu) && hiIsMenu(menu) && isCallable('hiGetMenuItems)
      car(errset(hiGetMenuItems(menu) nil))
      car(errset(menu->_menuItemList nil))
    )
    found = nil
    when(listp(items)
      foreach(it items
        when(it == targetSym || (symbolp(it) && it == targetSym)
          found = t
        )
        when(!found && car(errset(it->_name nil)) == targetSym
          found = t
        )
      )
    )
    found
  )
)

procedure(VAB_AppendPopupItem(menu itemName itemText callbackStr)
  when(isCallable('hiIsMenu) && hiIsMenu(menu) &&
       !VAB_MenuHasItem(menu itemName) &&
       !VAB_MenuHasItem(menu 'VAB_CtxCopyForAI) &&
       !VAB_MenuHasItem(menu 'VAB_CtxCopyForAIView)
    let((items idx item)
      items = car(errset(hiGetMenuItems(menu) nil))
      idx = if(listp(items) length(items) 0)
      item = hiCreateMenuItem(
        ?name itemName
        ?itemText itemText
        ?callback callbackStr
      )
      car(errset(hiInsertMenuItem(menu item idx) nil))
    )
  )
)

procedure(VAB_InjectSchPopupsPostInstall(args)
  ; Deduplicate by hiMenu handle across all 18 R1-verified Schematic/Symbol popup categories
  ; so _mapCallback on shared menus stays intact while adding Copy for AI once.
  let((cats seen menu editCount viewCount)
    errset(VAB_InstallMenuBuilder() nil)
    errset(VAB_EnsureBindKeys() nil)
    cats = '(
      "instance" "wire" "schPin" "instPin" "label" "marker"
      "schNone" "schMultiple" "schStandard"
      "shapes" "symPin" "symNone" "symMultiple" "symStandard"
      "indexPin" "indexInstPin" "indexSheet" "border"
    )
    seen = makeTable("vabSchPopupSeen" nil)
    editCount = 0
    viewCount = 0
    foreach(cat cats
      when(isCallable('schGetPopUpMenu)
        menu = car(errset(schGetPopUpMenu(cat) nil))
        when(isCallable('hiIsMenu) && hiIsMenu(menu) && !seen[menu]
          seen[menu] = t
          when(VAB_AppendPopupItem(menu 'VAB_CtxCopyForAI "Copy for AI" "VAB_CopyForAI()")
            editCount = editCount + 1
          )
        )
      )
      when(isCallable('schGetViewPopUpMenu)
        menu = car(errset(schGetViewPopUpMenu(cat) nil))
        when(isCallable('hiIsMenu) && hiIsMenu(menu) && !seen[menu]
          seen[menu] = t
          when(VAB_AppendPopupItem(menu 'VAB_CtxCopyForAIView "Copy for AI" "VAB_CopyForAI()")
            viewCount = viewCount + 1
          )
        )
      )
    )
    list(editCount viewCount)
  )
)

procedure(VAB_LayoutPostInstallTrigger(args)
  ; Lazily complete Menu Builder and BindKey setup once Layout subsystems load.
  errset(VAB_InstallMenuBuilder() nil)
  errset(VAB_EnsureBindKeys() nil)
  t
)

procedure(VAB_InstallMenuBuilder()
  ; Official Menu Builder for Layout ("maskLayout" ONLY -> prevents XL/EXL duplicate)
  ; with "Any None" so empty-canvas RMB works, plus Navigator-only entries for
  ; Schematic & SchematicSymbol. Re-entrant / lazy-safe across editor autoloads.
  when(isCallable('mbRegisterAction) && isCallable('mbSetContextData)
    when(!VAB_MbLayoutInstalled && car(errset(deViewTypeIsRegistered("maskLayout") nil))
      when(car(errset(mbRegisterAction("maskLayout" "vabCopyForAI" "Copy for AI" "VAB_MbCopySelectionCB()" "t") nil))
        errset(mbSetContextData("maskLayout" "vabCopyForAI" "Any None" "Navigator Canvas" "Common") nil)
        VAB_MbLayoutInstalled = t
      )
    )
    when(!VAB_MbSchInstalled && car(errset(deViewTypeIsRegistered("schematic") nil))
      when(car(errset(mbRegisterAction("schematic" "vabCopyForAISchNav" "Copy for AI" "VAB_MbCopyNavCB()" "t") nil))
        errset(mbSetContextData("schematic" "vabCopyForAISchNav" "Any" "Navigator" "Common") nil)
        VAB_MbSchInstalled = t
      )
    )
    when(!VAB_MbSymInstalled && car(errset(deViewTypeIsRegistered("schematicSymbol") nil))
      when(car(errset(mbRegisterAction("schematicSymbol" "vabCopyForAISymNav" "Copy for AI" "VAB_MbCopyNavCB()" "t") nil))
        errset(mbSetContextData("schematicSymbol" "vabCopyForAISymNav" "Any" "Navigator" "Common") nil)
        VAB_MbSymInstalled = t
      )
    )
    when(VAB_MbLayoutInstalled && VAB_MbSchInstalled && VAB_MbSymInstalled
      VAB_MenuBuilderInstalled = t
    )
  )
)

procedure(VAB_ExtractKwArg(args keySym altSym)
  let((cur found)
    cur = args
    while(cur && !found
      when(car(cur) == keySym || car(cur) == altSym
        found = cadr(cur)
      )
      cur = cdr(cur)
    )
    found
  )
)

procedure(VAB_HistoryMenuWrapper(axlSession historySDB)
  let((prevItems ourItems sessName histArg cbStr)
    prevItems = nil
    when(VAB_PrevHistoryMenuFn && !VAB_InHistoryMenuHook
      VAB_InHistoryMenuHook = t
      prevItems = car(errset(funcall(VAB_PrevHistoryMenuFn axlSession historySDB) nil))
      VAB_InHistoryMenuHook = nil
    )
    sessName = VAB_ResolveMaestroSessionName(axlSession)
    histArg = cond(
      (fixp(historySDB) sprintf(nil "%d" historySDB))
      (stringp(historySDB) sprintf(nil "%L" historySDB))
      (isCallable('axlGetHistoryName)
        let((hn)
          hn = VAB_NonEmptyStr(car(errset(axlGetHistoryName(historySDB) nil)))
          if(hn sprintf(nil "%L" hn) "nil")
        )
      )
      (t "nil")
    )
    cbStr = sprintf(nil "VAB_CopyMaestroHistoryCB(%s %s)"
      (if sessName sprintf(nil "%L" sessName) "nil")
      histArg
    )
    ourItems = list(list("Copy for AI" cbStr "false"))
    if(listp(prevItems) then append(prevItems ourItems) else ourItems)
  )
)

procedure(VAB_ResultMenuWrapper(@rest _args)
  let((prevItems ourItems adeSession sessName cbStr)
    prevItems = nil
    when(VAB_PrevResultMenuFn && !VAB_InResultMenuHook
      VAB_InResultMenuHook = t
      prevItems = car(errset(apply(VAB_PrevResultMenuFn _args) nil))
      VAB_InResultMenuHook = nil
    )
    adeSession = or(
      VAB_ExtractKwArg(_args '?adeSession 'adeSession)
      VAB_ExtractKwArg(_args '?session 'session)
      when(listp(_args) && _args && !symbolp(car(_args)) car(_args))
    )
    sessName = VAB_ResolveMaestroSessionName(adeSession)
    cbStr = if(sessName
      sprintf(nil "VAB_CopyMaestroResultCB(%L)" sessName)
      "VAB_CopyMaestroResultCB(nil)"
    )
    ourItems = list(list("Copy for AI" cbStr "false"))
    if(listp(prevItems) then append(prevItems ourItems) else ourItems)
  )
)

procedure(VAB_InstallMaestroHooks()
  ; Safe anti-overwrite installation for axlGetDataViewHistoryUserMenu and
  ; IC25.1 axlGetCustomOutputResultMenu(@rest _args), with self-chain recursion guard.
  let((pol)
    pol = VAB_MaestroHookPolicy
    unless(pol == "off"
      ; 1) History right-click hook
      let((curFn ourFn shouldInstall)
        ourFn = getd('VAB_HistoryMenuWrapper)
        curFn = getd('axlGetDataViewHistoryUserMenu)
        shouldInstall = nil
        cond(
          (VAB_HistoryMenuInstalled && curFn == ourFn nil)
          (curFn == ourFn || (VAB_OurHistoryMenuFn && curFn == VAB_OurHistoryMenuFn)
            VAB_HistoryMenuInstalled = t
            nil
          )
          (!curFn shouldInstall = t)
          (pol == "preserve"
            printf("[Virtuoso Agent] Preserving existing axlGetDataViewHistoryUserMenu (policy=preserve)\n")
          )
          (pol == "override" shouldInstall = t)
          (t ; "chain" default
            VAB_PrevHistoryMenuFn = curFn
            shouldInstall = t
          )
        )
        when(shouldInstall && ourFn
          putd('axlGetDataViewHistoryUserMenu ourFn)
          VAB_OurHistoryMenuFn = ourFn
          VAB_HistoryMenuInstalled = t
        )
      )

      ; 2) IC25.1 Results view right-click hook (@rest _args prevents keyword crashes)
      let((curResFn ourResFn shouldInstallRes)
        ourResFn = getd('VAB_ResultMenuWrapper)
        curResFn = getd('axlGetCustomOutputResultMenu)
        shouldInstallRes = nil
        cond(
          (VAB_ResultMenuInstalled && curResFn == ourResFn nil)
          (curResFn == ourResFn || (VAB_OurResultMenuFn && curResFn == VAB_OurResultMenuFn)
            VAB_ResultMenuInstalled = t
            nil
          )
          (!curResFn shouldInstallRes = t)
          (pol == "preserve"
            printf("[Virtuoso Agent] Preserving existing axlGetCustomOutputResultMenu (policy=preserve)\n")
          )
          (pol == "override" shouldInstallRes = t)
          (t
            VAB_PrevResultMenuFn = curResFn
            shouldInstallRes = t
          )
        )
        when(shouldInstallRes && ourResFn
          putd('axlGetCustomOutputResultMenu ourResFn)
          VAB_OurResultMenuFn = ourResFn
          VAB_ResultMenuInstalled = t
        )
      )
    )
  )
)

procedure(VAB_VivaWinInitHook(vivaWinId)
  let((hiWin menus)
    errset(VAB_EnsureBindKeys() nil)
    hiWin = when(isCallable('awvGetHiWindow)
      car(errset(awvGetHiWindow(vivaWinId) nil))
    )
    unless(hiWin hiWin = vivaWinId)
    when(hiWin
      menus = car(errset(hiGetBannerMenus(hiWin) nil))
      unless(member('VAB_EditorPulldown menus)
        unless(boundp('VAB_EditorPulldown) && VAB_EditorPulldown
          VAB_EditorPulldown = VAB_BuildMenu('VAB_EditorPulldown)
        )
        errset(hiInsertBannerMenu(hiWin VAB_EditorPulldown length(menus)) nil)
      )
    )
  )
)

procedure(VAB_InstallVivaHooks()
  when(isCallable('awvInitWindowFunctionAdd) && !VAB_VivaHookInstalled
    errset(awvInitWindowFunctionAdd('VAB_VivaWinInitHook) nil)
    VAB_VivaHookInstalled = t
  )
)

procedure(VAB_MenuTrigger(args)
  let((win menus)
    errset(VAB_InstallMenuBuilder() nil)
    errset(VAB_EnsureBindKeys() nil)
    win = when(listp(args) args->window)
    menus = when(win car(errset(hiGetBannerMenus(win) nil)))
    unless(boundp('VAB_EditorPulldown) && VAB_EditorPulldown
      VAB_EditorPulldown = VAB_BuildMenu('VAB_EditorPulldown)
    )
    if(menus && member('VAB_EditorPulldown menus) nil list(VAB_EditorPulldown))
  )
)

procedure(VAB_EnsureCIWMenu()
  let((ciwWin menus)
    ciwWin = or(
      when(isCallable('hiGetCIWindow) car(errset(hiGetCIWindow() nil)))
      car(errset(window(1) nil))
    )
    when(ciwWin
      menus = car(errset(hiGetBannerMenus(ciwWin) nil))
      when(listp(menus) && !member('VAB_CIWPulldown menus)
        unless(boundp('VAB_CIWPulldown) && VAB_CIWPulldown
          VAB_CIWPulldown = VAB_BuildMenu(
            'VAB_CIWPulldown
            "Copy Session Context for AI"
            "VAB_CopyCIWContext()"
          )
        )
        errset(hiInsertBannerMenu(ciwWin VAB_CIWPulldown length(menus)) nil)
      )
    )
  )
)

procedure(VAB_OnCurWindow(winId)
  errset(VAB_EnsureCIWMenu() nil)
  errset(VAB_InstallMenuBuilder() nil)
  errset(VAB_EnsureBindKeys() nil)
  when(numberp(winId) && winId > 0
    let((win sess menus)
      win = car(errset(window(winId) nil))
      when(win
        sess = or(
          car(errset(axlGetWindowSession(win) nil))
          car(errset(win~>davSession nil))
        )
        when(sess || VAB_IsVivaWindow(win car(errset(hiGetAppType(win) nil)))
          menus = car(errset(hiGetBannerMenus(win) nil))
          unless(member('VAB_EditorPulldown menus)
            unless(boundp('VAB_EditorPulldown) && VAB_EditorPulldown
              VAB_EditorPulldown = VAB_BuildMenu('VAB_EditorPulldown)
            )
            errset(hiInsertBannerMenu(win VAB_EditorPulldown length(menus)) nil)
          )
        )
      )
    )
  )
)

procedure(VAB_InstallMenus()
  let((viewTypes appInfo regOk needMenu needSchPost needLayPost)
    viewTypes = list(
      "schematic"
      "schematicSymbol"
      "maskLayout"
      "maskLayoutXL"
      "maskLayoutEXL"
      "maskLayoutGXL"
      "adexl"
      "maestro"
    )
    foreach(vt viewTypes
      regOk = car(errset(deViewTypeIsRegistered(vt) nil))
      appInfo = when(regOk car(errset(deGetAppInfo(vt) nil)))
      when(appInfo
        needMenu = !member('VAB_MenuTrigger appInfo->userMenuTrigList)
        needSchPost = member(vt '("schematic" "schematicSymbol")) &&
                      !member('VAB_InjectSchPopupsPostInstall appInfo->userPostInstallTrigList)
        needLayPost = member(vt '("maskLayout" "maskLayoutXL" "maskLayoutEXL" "maskLayoutGXL")) &&
                      !member('VAB_LayoutPostInstallTrigger appInfo->userPostInstallTrigList)
        cond(
          (needMenu && needSchPost
            errset(deRegUserTriggers(vt nil 'VAB_MenuTrigger 'VAB_InjectSchPopupsPostInstall) nil)
          )
          (needMenu && needLayPost
            errset(deRegUserTriggers(vt nil 'VAB_MenuTrigger 'VAB_LayoutPostInstallTrigger) nil)
          )
          (needMenu
            errset(deRegUserTriggers(vt nil 'VAB_MenuTrigger nil) nil)
          )
          (needSchPost
            errset(deRegUserTriggers(vt nil nil 'VAB_InjectSchPopupsPostInstall) nil)
          )
          (needLayPost
            errset(deRegUserTriggers(vt nil nil 'VAB_LayoutPostInstallTrigger) nil)
          )
        )
      )
    )
    VAB_InstallMenuBuilder()
    VAB_InstallMaestroHooks()
    VAB_InstallVivaHooks()
    when(isCallable('hiUnregCurWindowTrigger)
      errset(hiUnregCurWindowTrigger('VAB_OnCurWindow) nil)
    )
    errset(hiRegCurWindowTrigger('VAB_OnCurWindow) nil)
    VAB_CurWinTriggerInstalled = t
    VAB_EnsureCIWMenu()
    ; CIW banner menus may be finalized after .cdsinit finishes; enqueue a deferred check.
    when(isCallable('hiEnqueueCmd)
      errset(hiEnqueueCmd("VAB_EnsureCIWMenu()") nil)
    )
    when(isCallable('hiRegTimer)
      errset(hiRegTimer("VAB_EnsureCIWMenu()" 20) nil)
    )
    VAB_MenuInstalled = t
  )
)

procedure(VAB_EnsureBindKey(pfx key cmd @optional (force nil))
  let((cur isBlank isOurs)
    cur = when(isCallable('hiGetBindKey)
      car(errset(hiGetBindKey(pfx key) nil))
    )
    isBlank = (!cur || !stringp(cur) || strlen(VAB_TrimStr(cur)) == 0 || cur == "nil")
    isOurs = (stringp(cur) && index(cur "VAB_") == 1)
    when(force || isBlank || (isOurs && cur != cmd)
      errset(hiSetBindKey(pfx key cmd) nil)
    )
  )
)

procedure(VAB_EnsureBindKeys()
  let((prefixes targetBindings forceFlag)
    prefixes = car(errset(hiGetBindKeyPrefixList() nil))
    forceFlag = (getShellEnvVar("VIRTUOSO_AGENT_FORCE_BINDKEYS") == "1")
    ; True R1 empirically verified BindKey prefixes across IC6.1.8 & IC25.1
    targetBindings = list(
      list("Command Interpreter" "VAB_CopyCIWContext()")
      list("Schematics" "VAB_CopyForAI()")
      list("Symbol" "VAB_CopyForAI()")
      list("Layout" "VAB_CopyForAI()")
      list("Virtuoso XL" "VAB_CopyForAI()")
      list("VLS-EXL" "VAB_CopyForAI()")
      list("VLS-MXL" "VAB_CopyForAI()")
      list("adexl" "VAB_CopyForAI()")
      list("vivaGraph" "VAB_CopyVivaContext(\"vivaGraph\")")
      list("vivaBrowser" "VAB_CopyVivaContext(\"vivaBrowser\")")
      list("vivaCalculator" "VAB_CopyVivaContext(\"vivaCalculator\")")
    )
    when(listp(prefixes)
      foreach(pair targetBindings
        when(member(car(pair) prefixes)
          VAB_EnsureBindKey(car(pair) "Ctrl Shift<Key>c" cadr(pair) forceFlag)
        )
      )
    )
    VAB_BindKeysInstalled = t
  )
)

procedure(VAB_InstallBindKeys()
  VAB_EnsureBindKeys()
)

procedure(VAB_InstallAll()
  VAB_InstallMenus()
  VAB_InstallBindKeys()
  t
)
