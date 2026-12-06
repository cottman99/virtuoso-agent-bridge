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
unless(boundp('VAB_IdCounter) VAB_IdCounter = 0)
unless(boundp('VAB_RngSeeded) VAB_RngSeeded = nil)
unless(boundp('VAB_MenuInstalled) VAB_MenuInstalled = nil)
unless(boundp('VAB_BindKeysInstalled) VAB_BindKeysInstalled = nil)
unless(boundp('VAB_VivaHookInstalled) VAB_VivaHookInstalled = nil)
unless(boundp('VAB_MenuBuilderInstalled) VAB_MenuBuilderInstalled = nil)
unless(boundp('VAB_HistoryMenuInstalled) VAB_HistoryMenuInstalled = nil)
unless(boundp('VAB_ResultMenuInstalled) VAB_ResultMenuInstalled = nil)
unless(boundp('VAB_PrevHistoryMenuFn) VAB_PrevHistoryMenuFn = nil)
unless(boundp('VAB_PrevResultMenuFn) VAB_PrevResultMenuFn = nil)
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
  path
)

procedure(VAB_ContextsDir()
  VAB_EnsureDir(strcat(VAB_AgentHome() "/contexts"))
)

procedure(VAB_SessionsDir()
  VAB_EnsureDir(strcat(VAB_AgentHome() "/sessions"))
)

; ----------------------------------------------------------------------------
; String / JSON / Time / ID Helpers (Pure SKILL, zero subprocess overhead)
; ----------------------------------------------------------------------------
procedure(VAB_JsonEscape(str)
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
            (ch == "\\" "\\\\")
            (ch == "\"" "\\\"")
            (ch == "\n" "\\n")
            (ch == "\r" "\\r")
            (ch == "\t" "\\t")
            (t ch)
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
  let((h)
    h = or(getShellEnvVar("HOSTNAME") getShellEnvVar("HOST"))
    when(!h || strlen(h) == 0
      h = let((ipcRes)
        ipcRes = car(errset(getHostName() nil))
        if(stringp(ipcRes) ipcRes nil)
      )
    )
    if(h && strlen(h) > 0 then h else "localhost")
  )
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
  ; Parse getCurrentTime() ("Apr  6 18:20:30 2026") into compact ISO timestamp.
  let((raw toks mon day timeParts year)
    raw = getCurrentTime()
    toks = parseString(raw " ")
    if(length(toks) >= 4 then
      mon = VAB_MonthNum(nth(0 toks))
      day = atoi(nth(1 toks))
      timeParts = parseString(nth(2 toks) ":")
      year = atoi(nth(3 toks))
      if(length(timeParts) >= 3 then
        sprintf(nil "%04d-%02d-%02dT%02d:%02d:%02dZ"
          year mon day atoi(nth(0 timeParts)) atoi(nth(1 timeParts)) atoi(nth(2 timeParts))
        )
      else
        "2026-01-01T00:00:00Z"
      )
    else
      "2026-01-01T00:00:00Z"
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

procedure(VAB_WriteContextJson(
  edaTag editor scope wsPath designStr shortDesign
  items unionBox modified mtime mtimePath
)
  let((host shortHost edaVer cid uri label markdown copyText
       pid sock disp ctxDir tmpPath finalPath port itemJsonList
       mtimeNsStr)
    itemJsonList = foreach(mapcar it items VAB_SelectionItemJson(it))
    host = VAB_Hostname()
    shortHost = VAB_ShortHost(host)
    edaVer = VAB_ExtractVersion()
    cid = VAB_MintHexId()
    uri = sprintf(nil "eda://c/%s" cid)

    let((selSummary edaTitle)
      selSummary = VAB_SelectionSummaryLabel(items)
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

    ctxDir = VAB_ContextsDir()
    tmpPath = sprintf(nil "%s/%s.json.tmp.%d" ctxDir cid pid)
    finalPath = sprintf(nil "%s/%s.json" ctxDir cid)

    port = outfile(tmpPath "w")
    when(port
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
      fprintf(port "    \"pid\": %d,\n" pid)
      fprintf(port "    \"sock\": %s,\n" VAB_JsonString(sock))
      fprintf(port "    \"display\": %s\n" VAB_JsonString(disp))
      fprintf(port "  },\n")
      fprintf(port "  \"selection\": [%s],\n" buildString(itemJsonList ", "))
      fprintf(port "  \"branch_items\": [],\n")
      fprintf(port "  \"bbox_uu\": %s,\n" VAB_BBoxJson(unionBox))
      fprintf(port "  \"revision\": {\n")
      fprintf(port "    \"kind\": \"db_modified\",\n")
      fprintf(port "    \"modified\": %s,\n" modified)
      fprintf(port "    \"mtime\": %d,\n" or(mtime 0))
      fprintf(port "    \"stat_mtime_ns\": %s,\n" mtimeNsStr)
      fprintf(port "    \"path\": %s\n" VAB_JsonString(mtimePath))
      fprintf(port "  }\n")
      fprintf(port "}\n")
      errset(drain(port) nil)
      close(port)
      renameFile(tmpPath finalPath)
      VAB_PruneContexts(ctxDir)
    )

    VAB_PushClipboard(copyText label uri)
    printf("[Virtuoso Agent] Copied context: %s -> %s\n" uri finalPath)
    cid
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

procedure(VAB_SelectionItem(obj idx)
  let((name kind comp layer net bbox lpp masterLib masterCell masterView)
    name = or(
      VAB_SafeStr(car(errset(obj~>name nil)))
      VAB_SafeStr(car(errset(obj~>net~>name nil)))
      VAB_SafeStr(car(errset(obj~>theLabel nil)))
      sprintf(nil "obj_%d" idx)
    )
    kind = or(VAB_SafeStr(car(errset(obj~>objType nil))) "object")
    masterLib = VAB_SafeStr(car(errset(obj~>libName nil)))
    masterCell = VAB_SafeStr(car(errset(obj~>cellName nil)))
    masterView = VAB_SafeStr(car(errset(obj~>viewName nil)))
    comp = when(masterCell && strlen(masterCell) > 0
      if(masterLib && masterView
        sprintf(nil "%s:%s:%s" masterLib masterCell masterView)
        masterCell
      )
    )
    lpp = car(errset(obj~>lpp nil))
    layer = when(listp(lpp) && car(lpp) VAB_SafeStr(car(lpp)))
    net = VAB_SafeStr(car(errset(obj~>net~>name nil)))
    bbox = VAB_BBoxNums(car(errset(obj~>bBox nil)))
    list(name kind comp layer net bbox)
  )
)

procedure(VAB_MakeSelectionItem(name kind @optional (comp nil) (layer nil) (net nil) (bbox nil))
  list(name kind comp layer net bbox)
)

procedure(VAB_SelectionItemJson(item)
  let((name kind comp layer net bbox parts)
    name = nth(0 item)
    kind = nth(1 item)
    comp = nth(2 item)
    layer = nth(3 item)
    net = nth(4 item)
    bbox = nth(5 item)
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
    when(net
      parts = append(parts list(sprintf(nil "\"net\": %s" VAB_JsonString(net))))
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

procedure(VAB_EditorFromApp(appType viewName)
  let((lowApp lowView)
    lowApp = if(appType lowerCase(appType) "")
    lowView = if(viewName lowerCase(viewName) "")
    cond(
      (index(lowApp "layout") || index(lowView "layout") "layout")
      (index(lowApp "symbol") || index(lowView "symbol") "symbol")
      (index(lowApp "ade") || index(lowApp "maestro") || lowView == "maestro" "maestro")
      (index(lowApp "viva") || index(lowApp "wave") "viva")
      (t "schematic")
    )
  )
)

procedure(VAB_SelectionSummaryLabel(items)
  let((n names)
    n = length(items)
    cond(
      (n == 0 "")
      (n <= 3
        names = foreach(mapcar it items car(it))
        buildString(names ",")
      )
      (t
        sprintf(nil "%s,%s +%d" car(nth(0 items)) car(nth(1 items)) n - 2)
      )
    )
  )
)

procedure(VAB_IsVivaWindow(win appType)
  let((lowApp isPlot)
    lowApp = if(appType lowerCase(appType) "")
    isPlot = when(win && isCallable('awvIsPlotWindow)
      car(errset(awvIsPlotWindow(win) nil))
    )
    or(isPlot index(lowApp "viva") index(lowApp "waveform"))
  )
)

procedure(VAB_GetVivaSelectionSnapshot(win)
  let((items waves stripNum markers sigs idx)
    items = '()
    idx = 0
    when(win && isCallable('awvGetSelectedTraceWaveforms)
      waves = car(errset(awvGetSelectedTraceWaveforms(win) nil))
      stripNum = if(isCallable('awvGetStripNumberOfSelectedTrace)
        car(errset(awvGetStripNumberOfSelectedTrace(win) nil))
        nil
      )
      when(listp(waves)
        foreach(w waves
          when(idx < 50
            idx = idx + 1
            let((wName)
              wName = or(VAB_SafeStr(car(errset(w~>waveName nil))) VAB_SafeStr(w) sprintf(nil "trace_%d" idx))
              items = append(items list(VAB_MakeSelectionItem(wName "trace" nil nil (if stripNum sprintf(nil "strip:%L" stripNum) nil))))
            )
          )
        )
      )
    )
    when(isCallable('_vivaGetSelectedMarker)
      markers = car(errset(_vivaGetSelectedMarker(win) nil))
      when(listp(markers)
        foreach(m markers
          when(idx < 50
            idx = idx + 1
            items = append(items list(VAB_MakeSelectionItem(or(VAB_SafeStr(m) sprintf(nil "marker_%d" idx)) "marker")))
          )
        )
      )
    )
    when(isCallable('_rdbGetSelectedResultsSignals)
      sigs = car(errset(_rdbGetSelectedResultsSignals(win) nil))
      when(listp(sigs)
        foreach(s sigs
          when(idx < 50
            idx = idx + 1
            items = append(items list(VAB_MakeSelectionItem(or(VAB_SafeStr(s) sprintf(nil "signal_%d" idx)) "signal")))
          )
        )
      )
    )
    items
  )
)

procedure(VAB_CopyMaestroContext(maeSess @optional (historySDB nil) (extraItems nil) (scopeOverride nil))
  let((sdb items cv lib cell view ddId sdbPath wsPath designStr shortDesign
       histHandle histName cellsDetails tests corners enabledTests)
    sdb = car(errset(axlGetMainSetupDB(maeSess) nil))
    cv = car(errset(axlGetWindowCellView(maeSess) nil))
    unless(cv
      let((win)
        win = car(errset(hiGetCurrentWindow() nil))
        when(win cv = car(errset(geGetWindowCellView(win) nil)))
      )
    )
    lib = when(cv VAB_SafeStr(car(errset(cv~>libName nil))))
    cell = when(cv VAB_SafeStr(car(errset(cv~>cellName nil))))
    view = when(cv VAB_SafeStr(car(errset(cv~>viewName nil))))
    ddId = when(cv car(errset(dbGetCellViewDdId(cv) nil)))
    sdbPath = cond(
      (isCallable('axlGetSessionSetupDBFile) && sdb car(errset(axlGetSessionSetupDBFile(sdb) nil)))
      (ddId car(errset(ddGetObjReadPath(ddId) nil)))
      (t nil)
    )
    wsPath = or(sdbPath getWorkingDir() "")
    designStr = cond(
      (lib && cell && view sprintf(nil "%s:%s:%s" lib cell view))
      (t sprintf(nil "maestro:%s" VAB_SafeStr(maeSess)))
    )
    shortDesign = if(cell then sprintf(nil "%s:%s" cell or(view "maestro")) else VAB_SafeStr(maeSess))

    items = if(listp(extraItems) extraItems '())
    when(isCallable('maeGetResultsViewSelectedCellsDetails)
      cellsDetails = car(errset(maeGetResultsViewSelectedCellsDetails(maeSess) nil))
      when(listp(cellsDetails)
        foreach(row cellsDetails
          when(listp(row)
            let((pt tn oname)
              pt = VAB_SafeStr(nth(0 row))
              tn = VAB_SafeStr(nth(1 row))
              oname = VAB_SafeStr(nth(2 row))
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

    histHandle = or(
      historySDB
      when(isCallable('axlGetCurrentHistory) car(errset(axlGetCurrentHistory(maeSess) nil)))
    )
    histName = when(histHandle && isCallable('axlGetHistoryName)
      car(errset(axlGetHistoryName(histHandle) nil))
    )
    when(histName
      items = append(items list(VAB_MakeSelectionItem(VAB_SafeStr(histName) "history")))
    )

    when(sdb && isCallable('axlGetTests)
      tests = car(errset(axlGetTests(sdb) nil))
      when(listp(tests) && listp(cadr(tests))
        foreach(tname cadr(tests)
          when(length(items) < 50
            let((th en)
              th = when(isCallable('axlGetTest) car(errset(axlGetTest(sdb tname) nil)))
              en = if(th && isCallable('axlGetEnabled)
                car(errset(axlGetEnabled(th) nil))
                t
              )
              when(en
                items = append(items list(VAB_MakeSelectionItem(VAB_SafeStr(tname) "test")))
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
            let((ch en)
              ch = when(isCallable('axlGetCorner) car(errset(axlGetCorner(sdb cname) nil)))
              en = if(ch && isCallable('axlGetEnabled)
                car(errset(axlGetEnabled(ch) nil))
                t
              )
              when(en
                items = append(items list(VAB_MakeSelectionItem(VAB_SafeStr(cname) "corner")))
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
              let((vh en)
                vh = when(isCallable('axlGetVar) car(errset(axlGetVar(sdb vname) nil)))
                en = if(vh && isCallable('axlGetEnabled)
                  car(errset(axlGetEnabled(vh) nil))
                  t
                )
                when(en
                  items = append(items list(VAB_MakeSelectionItem(VAB_SafeStr(vname) "var")))
                )
              )
            )
          )
        )
      )
    )
    when(sdb && isCallable('axlGetOutputs)
      let((outs)
        outs = car(errset(axlGetOutputs(sdb) nil))
        when(listp(outs) && listp(cadr(outs))
          foreach(oname cadr(outs)
            when(length(items) < 50
              items = append(items list(VAB_MakeSelectionItem(VAB_SafeStr(oname) "output")))
            )
          )
        )
      )
    )

    let((modified mtime)
      modified = if(car(errset(maeIsSetupModified(?session maeSess) nil)) then "true" else "false")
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
  let((items wsPath designStr shortDesign mtime editor ddObj objPath)
    items = '()
    when(file && strlen(VAB_SafeStr(file)) > 0
      items = append(items list(VAB_MakeSelectionItem(VAB_SafeStr(file) "file")))
    )
    when(cat && strlen(VAB_SafeStr(cat)) > 0
      items = append(items list(VAB_MakeSelectionItem(VAB_SafeStr(cat) "category")))
    )
    ddObj = cond(
      (lib && cell && view car(errset(ddGetObj(lib cell view) nil)))
      (lib && cell car(errset(ddGetObj(lib cell) nil)))
      (lib car(errset(ddGetObj(lib) nil)))
      (t nil)
    )
    objPath = when(ddObj car(errset(ddGetObjReadPath(ddObj) nil)))
    wsPath = or(objPath getWorkingDir() "")
    designStr = cond(
      (lib && cell && view sprintf(nil "%s:%s:%s" lib cell view))
      (lib && cell sprintf(nil "%s:%s" lib cell))
      (lib lib)
      (t "LibraryManager")
    )
    shortDesign = cond(
      (cell && view sprintf(nil "%s:%s" cell view))
      (cell cell)
      (lib lib)
      (t "LibMgr")
    )
    editor = VAB_EditorFromApp(nil view)
    mtime = if(objPath && (isDir(objPath) || isFile(objPath))
      fileTimeModified(objPath)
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
      objPath
    )
  )
)

procedure(VAB_MbCopySelectionCB(@optional (obj nil))
  VAB_CopyForAI("selection")
)

procedure(VAB_MbCopyNavCB(@optional (obj nil))
  VAB_CopyForAI("selection")
)

procedure(VAB_CopyForAI(@optional (scopeOverride nil))
  let((win cv maeSess appType sel lib cell view ddId cvPath wsPath designStr
       shortDesign scope editor items idx unionBox modified mtime mtimePath)
    win = car(errset(hiGetCurrentWindow() nil))
    cv = when(win car(errset(geGetWindowCellView(win) nil)))
    unless(cv
      cv = car(errset(geGetEditCellView() nil))
    )
    maeSess = when(win
      or(
        car(errset(axlGetWindowSession(win) nil))
        car(errset(win~>davSession nil))
      )
    )
    appType = when(win car(errset(hiGetAppType(win) nil)))

    if(maeSess then
      VAB_CopyMaestroContext(maeSess nil nil scopeOverride)
    else
      if(VAB_IsVivaWindow(win appType) then
        items = VAB_GetVivaSelectionSnapshot(win)
        wsPath = or(getWorkingDir() "")
        designStr = or(VAB_SafeStr(car(errset(hiGetWindowName(win) nil))) "ViVA")
        shortDesign = designStr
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
        )
      else
        sel = when(win car(errset(geGetSelSet(win) nil)))
        unless(listp(sel) sel = nil)

        lib = when(cv VAB_SafeStr(car(errset(cv~>libName nil))))
        cell = when(cv VAB_SafeStr(car(errset(cv~>cellName nil))))
        view = when(cv VAB_SafeStr(car(errset(cv~>viewName nil))))
        ddId = when(cv car(errset(dbGetCellViewDdId(cv) nil)))
        cvPath = when(ddId car(errset(ddGetObjReadPath(ddId) nil)))
        mtimePath = when(cv car(errset(cv~>fileName nil)))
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

        items = '()
        idx = 0
        foreach(obj sel
          when(idx < 50
            idx = idx + 1
            items = append(items list(VAB_SelectionItem(obj idx)))
          )
        )
        unionBox = VAB_UnionBBox(items when(cv car(errset(cv~>bBox nil))))
        scope = or(scopeOverride if(items "selection" "design"))
        editor = VAB_EditorFromApp(appType view)
        modified = if(cv && car(errset(dbIsCellViewModified(cv) nil)) then "true" else "false")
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
  let((sep toks)
    sep = strcat(" " buildString(list(intToChar(9))) buildString(list(intToChar(10))))
    toks = parseString(data sep)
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

procedure(VAB_IpcFinishHandler(ipcId status)
  printf("[Virtuoso Agent ipc=%L] exited status=%L\n" ipcId status)
  when(status != 0 && strlen(VAB_StderrBuf) > 0
    printf("[Virtuoso Agent stderr]\n%s\n" VAB_StderrBuf)
  )
  VAB_StderrBuf = ""
  VAB_IpcRxBuf = ""
)

procedure(VAB_StartDaemon()
  if(boundp('VAB_IpcHandle) && VAB_IpcHandle != 'unbound && ipcIsAliveProcess(VAB_IpcHandle) then
    printf("[Virtuoso Agent] Daemon already running (ipc=%L sock=%s)\n"
      VAB_IpcHandle VAB_LastSockPath)
    VAB_IpcHandle
  else
    let((pid sDir sockPath disp ver cwd cmd)
      unless(strlen(VAB_DaemonScript) > 0 && isFile(VAB_DaemonScript)
        error("VAB_DaemonScript is not set to an existing virtuoso_agent_daemon.py file")
      )
      VAB_IpcRxBuf = ""
      pid = ipcGetPid()
      sDir = VAB_SessionsDir()
      sockPath = sprintf(nil "%s/%d.sock" sDir pid)
      VAB_LastSockPath = sockPath
      disp = or(getShellEnvVar("DISPLAY") "")
      ver = VAB_ExtractVersion()
      cwd = getWorkingDir()
      cmd = sprintf(nil
        "/usr/bin/env -u LD_LIBRARY_PATH -u LD_PRELOAD %s -u %s --virtuoso-pid %d --sock %s --sessions-dir %s --version %s --display %s --cwd %s"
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
procedure(VAB_BuildMenu(menuSym @optional (copyText "Copy for AI"))
  hiCreatePulldownMenu(
    menuSym
    "EDA Agent"
    list(
      hiCreateMenuItem(
        ?name 'VAB_MenuCopyForAI
        ?itemText copyText
        ?callback "VAB_CopyForAI()"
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
    items = car(errset(menu->_menuItemList nil))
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

procedure(VAB_InjectSchPopupsPostInstall(args)
  ; Deduplicate by hiMenu handle across all 18 Schematic/Symbol popup categories
  ; so _mapCallback on shared menus stays intact while adding Copy for AI once.
  let((cats seen menu isReadOnly editCount viewCount)
    cats = '(
      "design" "instance" "net" "wire" "label" "pin" "note" "sheet" "border"
      "background" "symbol" "symbolPin" "symbolLabel" "symbolShape"
      "symbolOrigin" "other" "solder" "flightline"
    )
    seen = makeTable("vabSchPopupSeen" nil)
    editCount = 0
    viewCount = 0
    isReadOnly = let((win cv)
      win = when(listp(args) args->window)
      cv = when(win car(errset(geGetWindowCellView(win) nil)))
      when(cv cv~>mode == "r")
    )
    foreach(cat cats
      when(!isReadOnly && isCallable('schGetPopUpMenu)
        menu = car(errset(schGetPopUpMenu(cat) nil))
        when(menu && !seen[menu]
          seen[menu] = t
          unless(VAB_MenuHasItem(menu 'VAB_CtxCopyForAI)
            errset(
              hiAddMenuItem(menu
                hiCreateMenuItem(
                  ?name 'VAB_CtxCopyForAI
                  ?itemText "Copy for AI"
                  ?callback "VAB_CopyForAI()"
                )
              )
              nil
            )
            editCount = editCount + 1
          )
        )
      )
      when(isCallable('schGetViewPopUpMenu)
        menu = car(errset(schGetViewPopUpMenu(cat) nil))
        when(menu && !seen[menu]
          seen[menu] = t
          unless(VAB_MenuHasItem(menu 'VAB_CtxCopyForAIView)
            errset(
              hiAddMenuItem(menu
                hiCreateMenuItem(
                  ?name 'VAB_CtxCopyForAIView
                  ?itemText "Copy for AI"
                  ?callback "VAB_CopyForAI()"
                )
              )
              nil
            )
            viewCount = viewCount + 1
          )
        )
      )
    )
    list(editCount viewCount)
  )
)

procedure(VAB_InstallMenuBuilder()
  ; Official Menu Builder for Layout ("maskLayout" ONLY -> prevents XL/EXL duplicate)
  ; and Navigator-only entries for Schematic (and SchematicSymbol when Menu Builder supports it).
  when(!VAB_MenuBuilderInstalled && isCallable('mbRegisterAction) && isCallable('mbSetContextData)
    errset(mbRegisterAction("maskLayout" "vabCopyForAI" "Copy for AI" "VAB_MbCopySelectionCB()" "t") nil)
    errset(mbSetContextData("maskLayout" "vabCopyForAI" "Any" "Navigator Canvas" "Common") nil)
    errset(mbRegisterAction("schematic" "vabCopyForAISchNav" "Copy for AI" "VAB_MbCopyNavCB()" "t") nil)
    errset(mbSetContextData("schematic" "vabCopyForAISchNav" "Any" "Navigator" "Common") nil)
    when(deGetAppInfo("schematicSymbol") && isCallable('mbGetRegisteredViewTypes) &&
         member("schematicSymbol" car(errset(mbGetRegisteredViewTypes() nil)))
      errset(mbRegisterAction("schematicSymbol" "vabCopyForAISymNav" "Copy for AI" "VAB_MbCopyNavCB()" "t") nil)
      errset(mbSetContextData("schematicSymbol" "vabCopyForAISymNav" "Any" "Navigator" "Common") nil)
    )
    VAB_MenuBuilderInstalled = t
  )
)

procedure(VAB_InstallMaestroHooks()
  ; Safe anti-overwrite installation for axlGetDataViewHistoryUserMenu and
  ; IC25.1 axlGetCustomOutputResultMenu(@key adeSession).
  let((pol)
    pol = VAB_MaestroHookPolicy
    unless(pol == "off"
      ; 1) History right-click hook
      let((curFn shouldInstall)
        curFn = getd('axlGetDataViewHistoryUserMenu)
        shouldInstall = nil
        cond(
          (VAB_HistoryMenuInstalled nil)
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
        when(shouldInstall
          putd('axlGetDataViewHistoryUserMenu
            lambda((axlSession historySDB)
              let((prevItems ourItems)
                prevItems = when(VAB_PrevHistoryMenuFn
                  car(errset(funcall(VAB_PrevHistoryMenuFn axlSession historySDB) nil))
                )
                ourItems = list(
                  list(
                    "Copy for AI"
                    sprintf(nil "VAB_CopyMaestroHistoryCB(%L %L)" axlSession historySDB)
                    "false"
                  )
                )
                if(listp(prevItems) then append(prevItems ourItems) else ourItems)
              )
            )
          )
          VAB_HistoryMenuInstalled = t
        )
      )

      ; 2) IC25.1 Results view right-click hook
      let((curResFn shouldInstallRes)
        curResFn = getd('axlGetCustomOutputResultMenu)
        shouldInstallRes = nil
        cond(
          (VAB_ResultMenuInstalled nil)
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
        when(shouldInstallRes
          evalstring(
            "procedure(axlGetCustomOutputResultMenu(@key adeSession)
               let((prevItems ourItems)
                 prevItems = when(VAB_PrevResultMenuFn
                   car(errset(funcall(VAB_PrevResultMenuFn ?adeSession adeSession) nil))
                 )
                 ourItems = list(
                   list(
                     \"Copy for AI\"
                     sprintf(nil \"VAB_CopyMaestroResultCB(%L)\" adeSession)
                     \"false\"
                   )
                 )
                 if(listp(prevItems) then append(prevItems ourItems) else ourItems)
               )
             )"
          )
          VAB_ResultMenuInstalled = t
        )
      )
    )
  )
)

procedure(VAB_VivaWinInitHook(vivaWinId)
  let((hiWin menus)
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
    ciwWin = car(errset(window(1) nil))
    when(ciwWin
      menus = car(errset(hiGetBannerMenus(ciwWin) nil))
      when(listp(menus) && !member('VAB_CIWPulldown menus)
        unless(boundp('VAB_CIWPulldown) && VAB_CIWPulldown
          VAB_CIWPulldown = VAB_BuildMenu('VAB_CIWPulldown "Copy Session Context for AI")
        )
        errset(hiInsertBannerMenu(ciwWin VAB_CIWPulldown length(menus)) nil)
      )
    )
  )
)

procedure(VAB_OnCurWindow(winId)
  errset(VAB_EnsureCIWMenu() nil)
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
  let((viewTypes appInfo ciwWin menus regOk needMenu needPost)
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
        needPost = member(vt '("schematic" "schematicSymbol")) &&
                   !member('VAB_InjectSchPopupsPostInstall appInfo->userPostInstallTrigList)
        cond(
          (needMenu && needPost
            errset(deRegUserTriggers(vt nil 'VAB_MenuTrigger 'VAB_InjectSchPopupsPostInstall) nil)
          )
          (needMenu
            errset(deRegUserTriggers(vt nil 'VAB_MenuTrigger nil) nil)
          )
          (needPost
            errset(deRegUserTriggers(vt nil nil 'VAB_InjectSchPopupsPostInstall) nil)
          )
        )
      )
    )
    VAB_InstallMenuBuilder()
    VAB_InstallMaestroHooks()
    VAB_InstallVivaHooks()
    errset(hiRegCurWindowTrigger('VAB_OnCurWindow) nil)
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

procedure(VAB_InstallBindKeys()
  let((prefixes targetPrefixes)
    prefixes = car(errset(hiGetBindKeyPrefixList() nil))
    ; True R1 empirically verified BindKey prefixes across IC6.1.8 & IC25.1
    targetPrefixes = list(
      "Command Interpreter"
      "Schematics"
      "Symbol"
      "Layout"
      "Virtuoso XL"
      "VLS-EXL"
      "VLS-MXL"
      "adexl"
      "vivaGraph"
      "vivaBrowser"
      "vivaCalculator"
    )
    when(listp(prefixes)
      foreach(pfx targetPrefixes
        when(member(pfx prefixes)
          errset(hiSetBindKey(pfx "Ctrl Shift<Key>c" "VAB_CopyForAI()") nil)
        )
      )
    )
    VAB_BindKeysInstalled = t
  )
)

procedure(VAB_InstallAll()
  VAB_InstallMenus()
  VAB_InstallBindKeys()
  t
)
