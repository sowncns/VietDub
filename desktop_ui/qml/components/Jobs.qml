import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Files
import QtCore
import QtMultimedia
import CapCap

Dialog {
    id: jobs
    objectName: "studioJobs"
    required property var host
    anchors.centerIn: parent
    width: Math.min(1180,host.width-36)
    height: Math.min(860,host.height-36)
    title: "Xử lý và hàng đợi"
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose
    readonly property var tasks: ["import","ocr","stt","translate","voice","srt","export","hybrid","region","original","shorten","context","summary","hooks","recap","review","preview","frame","audio","mixdown","split","join","mux","draft","speakers","clone","identity","dictionary"]
    readonly property var names: ["Nhập SRT","Quét chữ OCR","Giọng nói (STT)","Dịch phụ đề","Tạo giọng đọc","Xuất SRT","Xuất video","OCR + STT","Tìm vùng phụ đề","Xuất SRT gốc","Rút gọn phụ đề","Phân tích ngữ cảnh","Tóm tắt video","Gợi ý mở đầu","Kịch bản recap","Đánh giá kết quả","Xem thử 5 giây","Xuất khung hình","Tách âm gốc","Xuất bản phối","Xuất từng đoạn","Nối video","Thay âm thanh","Bản nháp CapCut","Phân vai thoại","Thêm giọng mẫu","Nhận diện xuyên tập","Từ điển phát âm"]
    readonly property var groups: [
        {name:"Tư liệu", items:["import","frame","audio","mux","join","split"]},
        {name:"Nhận dạng", items:["ocr","stt"], advanced:["region","speakers","review"]},
        {name:"Dịch và nội dung", items:["translate","shorten","context","summary","hooks","recap"]},
        {name:"Giọng đọc", items:["voice","dictionary","identity","clone","mixdown","preview"]},
        {name:"Xuất tệp", items:["export","original","srt","draft"]}
    ]
    readonly property int groupIndex: groups.findIndex(g=>g.items.includes(task === "hybrid" ? "ocr" : task) || g.advanced?.includes(task))
    readonly property var group: groups[groupIndex]
    property bool expanded: false
    readonly property var menuItems: (group?.items || []).concat(expanded ? group?.advanced || [] : [])
    readonly property var settingsRows: [
        [],
        [["Ngôn ngữ gốc", sourceBox.currentText], ["Vùng OCR", regionBox.currentText], ["Chế độ OCR", qualityBox.currentText], ["Nhận dạng giọng nói", recognizer.currentText]],
        [["Ngôn ngữ gốc", sourceBox.currentText], ["Dịch sang", targetBox.currentText],
         ["Dịch vụ", jobs.serviceLabel]],
        [["Ngôn ngữ", targetBox.currentText], ["Giọng đọc", voiceBox.currentText || "Chưa chọn"],
         ["Tốc độ", speedBox.value + "%"], ["Đồng bộ", syncBox.currentText]]
    ]
    readonly property var qualityNames: ["Nhanh", "Cân bằng", "Tiêu chuẩn", "Thích ứng"]
    property alias filterLogo: logoBox.checked
    property alias recognizerNames: recognizer.model
    property alias recognizerIndex: recognizer.currentIndex
    property alias qualityIndex: qualityBox.currentIndex
    readonly property int regionIndex: host.workspace.ocrRegion === "custom" && host.workspace.ocrRect?.length === 4
        ? 3 : host.workspace.ocrRegion ?? Math.min(2,jobSettings.region)
    function selectRegion(index) {
        if (index === 3) { areaDialog.open(); return }
        const ws = Object.assign({},host.workspace,{ocrRegion:index})
        if (host.store.saveContext(ws)) {
            host.workspace = ws
            jobSettings.region = index
        }
    }
    OcrAreaDialog { id: areaDialog; host: jobs.host }
    property alias regions: regionBox.model
    readonly property var providerIds: ["","","openai","google_ai_studio","ollama","browser_ai","deepseek","claude","openai_api"]
    readonly property var providerLabels: ["Google Translate","AI theo cấu hình VietDub Studio","OpenAI tương thích","Gemini","Ollama","Browser AI","DeepSeek","Claude","OpenAI"]
    readonly property var presetModels: ({
        deepseek:["deepseek-flash","deepseek-v4-pro"],
        google_ai_studio:["gemini-3.1-flash-lite","gemini-3.8-flash","gemini-4-hydrogen","gemini-4-neon"],
        claude:["claude-haiku-5-5","claude-sonnet-5-5","claude-opus-5-5"],
        openai_api:["gpt-5-mini","gpt-5-nano","gpt-5.4-mini","gpt-5.4"]
    })
    readonly property string providerId: providerIds[selectedProvider] || ""
    readonly property bool preset: !!presetModels[providerId]
    readonly property bool customProvider: !!providerId && !preset && providerId !== "browser_ai"
    readonly property bool keyReady: preset ? (hasApiKey && !!chosenModel)
        : (!customProvider || (!!chosenModel && (hasApiKey || providerId === "ollama")))
    readonly property string serviceLabel: providerLabels[selectedProvider] || ""
    function switchProvider(i) {
        if (i !== selectedProvider) {
            sessionKey = ""
            customModel = ""
            customUrl = ""
            selectedProvider = i
            modelIndex = 0
        }
    }
    property int selectedProvider: 0
    property string styleText: ""
    property string stylePreset: "general_default"
    readonly property var styleOptions: {
        const source = codes[sourceIndex]
        const all = host.store?.translationPresets || []
        const matching = all.filter(p => p.id === "general_default" ||
            (codes[targetIndex+1] === "vi" && (source === "auto" || p.languages.includes(source))))
        return matching.length ? matching : [{id:"general_default",labelVi:"Phụ đề tiêu chuẩn"}]
    }
    readonly property int styleIndex: Math.max(0, styleOptions.findIndex(p => p.id === stylePreset))
    readonly property string effectivePreset: styleOptions[styleIndex].id
    function chooseStyle(index) {
        stylePreset = styleOptions[index].id
        if (!saveStyle()) stylePreset = host.workspace.translationPreset || "general_default"
    }
    property bool checking: false
    property string checkMessage: ""
    property bool checkPassed: false
    property string sessionKey: ""
    property bool savedKey: false
    property int vaultRequest: 0
    property string vaultAction: ""
    property string vaultMessage: ""
    readonly property bool hasApiKey: !!sessionKey.trim() || savedKey
    function refreshVault() {
        ++vaultRequest
        savedKey = false
        vaultAction = ""
        vaultMessage = ""
        vaultTimer.restart()
    }
    Timer {
        id: vaultTimer
        interval: 350
        onTriggered: if (jobs.testable) jobs.keyAction("status")
    }
    function keyAction(action) {
        vaultTimer.stop()
        vaultAction = action
        vaultMessage = ""
        host.store.apiKeyAction(++vaultRequest, {action:action, provider:providerId,
            base:preset ? "" : customUrl.trim(), key:action === "save" ? sessionKey.trim() : ""})
    }
    property string customModel: ""
    property string customUrl: ""
    property int modelIndex: 0
    onSessionKeyChanged: { checkMessage = ""; vaultMessage = "" }
    onCustomUrlChanged: { sessionKey = ""; checkMessage = ""; refreshVault() }
    readonly property string chosenModel: preset ? (presetModels[providerId][modelIndex] || "") : customModel.trim()
    readonly property bool testable: preset || [2,4].includes(selectedProvider)
    onChosenModelChanged: checkMessage = ""
    onSelectedProviderChanged: { checkMessage = ""; refreshVault() }
    function saveStyle() {
        if (!host?.project || !host.store || (styleText === (host.workspace.translationStyle || "") &&
                stylePreset === (host.workspace.translationPreset || "general_default"))) return true
        const workspace = Object.assign({},host.workspace,{translationStyle:styleText,translationPreset:stylePreset})
        if (!host.store.saveContext(workspace)) return false
        host.workspace = workspace
        return true
    }
    function checkConnection() {
        if (!testable || running || checking || !host.store) return
        checkPassed = false
        if (!chosenModel || (!hasApiKey && providerId !== "ollama")) {
            checkMessage = "Chọn model và nhập API key trước."
            return
        }
        checking = true
        running = true
        checkMessage = "Đang kiểm tra…"
        host.store.run("check_api",{provider:providerId,model:chosenModel,key:sessionKey.trim(),useSavedKey:savedKey && !sessionKey.trim(),
            base:preset ? "" : customUrl.trim()},"")
    }
    required property var flow
    property alias sourceIndex: sourceBox.currentIndex
    property alias targetIndex: targetBox.currentIndex
    property alias syncIndex: syncBox.currentIndex
    property alias syncModes: syncBox.model
    property real voiceSpeed: speedBox.value / 100
    property alias voiceIndex: voiceBox.currentIndex
    readonly property var hardware: host?.store?.devices || ({})
    readonly property bool outputSettings: task === "export" || task === "preview" || task === "frame"
    readonly property string pixels: {
        const source = String(host?.project?.resolution || "").match(/(\d+)\s*×\s*(\d+)/)
        if (!source) return ""
        const w = Number(source[1]), h = Number(source[2])
        const ratio = aspectBox.currentIndex > 0 ? aspectBox.currentText.split(":").map(Number) : [w,h]
        const edge = [0,720,1080,1440,2160,4320][resolutionBox.currentIndex]
        if (!edge) {
            const x = aspectBox.currentIndex > 0 ? 2*Math.round(h*ratio[0]/ratio[1]/2) : w+w%2
            return x+" × "+(h+h%2)
        }
        const scale = edge / Math.min(...ratio)
        return ratio.map(n=>Math.max(2,2*Math.floor(n*scale/2))).join(" × ")
    }
    property alias enhancementIndex: enhancement.currentIndex
    property alias enhancementNames: enhancement.model
    property alias resolutionIndex: resolutionBox.currentIndex
    property alias resolutions: resolutionBox.model
    property string metricsText: ""
    property string historyText: ""
    property string lastLine: ""
    onHistoryTextChanged: if (!historyText) { lastLine = ""; lastStart = 0; lastKey = "" }
    // Start of the newest line in historyText and its shape with digits removed.
    // Repeated progress lines of the same shape replace each other.
    property int lastStart: 0
    property string lastKey: ""
    readonly property int historyLimit: 100000
    // Log views show only the tail; relaying out the whole log on every line
    // blocks the UI during long jobs. Copy still uses historyText.
    readonly property string historyTail: historyText.length <= 12000 ? historyText
        : "…\n" + historyText.slice(historyText.indexOf("\n", historyText.length - 12000) + 1)
    property double startedAt: 0
    property int elapsed: 0
    readonly property string statusText: (names[tasks.indexOf(task)] || task)
        + (exportPercent >= 0 ? " · " + exportPercent + "%" : "") + " · " + elapsed + " giây"
    Timer {
        interval: 1000
        repeat: true
        running: jobs.running
        onTriggered: jobs.elapsed = Math.floor((Date.now()-jobs.startedAt)/1000)
    }
    onRunningChanged: {
        if (running) { startedAt = Date.now(); metricsText = "" }
        else if (host.minimizedJob && !host.logVisible) host.restoreJob()
    }
    function logLine(line, progress) {
        const key = sessionKey.trim()
        const clean = key ? String(line).split(key).join("***") : String(line)
        const shape = progress ? clean.replace(/\d+([.,]\d+)?/g, "#") : ""
        lastLine = Qt.formatTime(new Date(), "HH:mm:ss") + "   " + clean
        let text = historyText
        if (shape && shape === lastKey && lastStart <= text.length) text = text.slice(0, lastStart)
        if (text.length > historyLimit) {
            const cut = text.indexOf("\n", text.length - historyLimit * 3 / 4)
            text = "…\n" + text.slice(cut + 1)
        }
        lastStart = text.length
        lastKey = shape
        historyText = text + lastLine + "\n"
    }
    property string task: "export"
    property bool running: false
    property int exportPercent: -1
    property string translationStatus: ""
    readonly property string translationProgress: translationStatus + " · " + elapsed + " giây"
    readonly property bool exporting: running && task === "export" && !checking
    property string message: ""
    property var response: ({})
    property var queue: []
    property var finished: []
    readonly property bool analysis: ["shorten","context","summary","hooks","recap"].includes(task)
    readonly property bool media: ["export","preview","frame","mixdown","draft"].includes(task)
    property url musicFile
    onClosed: sample.stop()
    MediaPlayer { id: sample; audioOutput: AudioOutput {} }
    Files.FileDialog {
        id: musicPicker
        nameFilters: ["Âm thanh (*.mp3 *.wav *.flac *.ogg *.m4a *.aac)"]
        onAccepted: jobs.musicFile = selectedFile
    }
    property alias exportFolder: jobSettings.exportFolder
    property bool stopping: false
    readonly property var codes: ["auto","zh","en","vi","ja","ko"]
    readonly property var languages: ["Tự nhận diện ngôn ngữ","Tiếng Trung","Tiếng Anh","Tiếng Việt","Tiếng Nhật","Tiếng Hàn"]
    Settings {
        id: jobSettings
        category: "StudioJobs"
        property string exportFolder: ""
        property int preferredAiDevice: 0
        property alias src: sourceBox.currentIndex
        property alias dst: targetBox.currentIndex
        property alias resolution: resolutionBox.currentIndex
        property alias enhanceMode: enhancement.currentIndex
        property alias noiseLevel: denoise.value
        property alias compressionLevel: compression.currentIndex
        property alias filterLogo: logoBox.checked
        property alias ocrWithSpeech: useSpeech.checked
        property alias sttModel: recognizer.currentIndex
        property alias smartOCR: smartBox.checked
        property alias quality: qualityBox.currentIndex
        property int region: 0
        property alias speed: speedBox.value
        property alias syncMode: syncBox.currentIndex
    }
    function showTask(key) {
        if (key === "hybrid") {
            key = "ocr"
            useSpeech.checked = true
        }
        host.playerView.pause()
        sample.stop()
        const oldGroup = groupIndex
        task = key
        if (key === "dictionary") dictionary.text = (host.workspace.pronunciations || []).map(e => e.key + " = " + e.value).join("\n")
        if (key === "identity") series.text = host.workspace.seriesTitle || ""
        if (oldGroup !== groupIndex || !visible) expanded = false
        if (group?.advanced?.includes(key)) expanded = true
        if (media) {
            mix.checked = !!host.workspace.voicePath
            original.value = mix.checked ? flow.sourceVolume : 1
            dub.value = 1
        }
        options.contentItem.contentY = 0
        const saved = host.workspace[key==="summary" ? "summaryNotes" : key]
        response = (analysis || key==="review") && typeof saved==="string" && saved ? {report:saved} : {}
        message = response.report ? "Đã lưu trong dự án" : ""
        open()
    }
    readonly property bool combinedScan: !flow.active && task === "ocr" && useSpeech.checked
    function saveDictionary() {
        const entries = [], seen = new Set()
        for (const line of dictionary.text.split("\n")) {
            if (!line.trim()) continue
            const pos = line.indexOf("=")
            const key = line.slice(0,pos).trim(), value = line.slice(pos+1).trim()
            if (pos < 1 || !key || !value || seen.has(key.toLowerCase())) {
                message = "Dòng sai hoặc trùng từ: " + line
                return
            }
            entries.push({key:key,value:value})
            seen.add(key.toLowerCase())
        }
        const ws = Object.assign({},host.workspace,{pronunciations:entries})
        if (!host.store.saveContext(ws)) { message = "Không lưu được từ điển."; return }
        host.workspace = ws
        message = "Đã lưu " + entries.length + " mục. Tạo lại giọng để nghe thay đổi."
    }
    function confirmVoices() {
        const mapping = {}
        for (let i=0; i<voices.count; ++i) {
            const row = voices.itemAt(i)
            if (!row.selected) continue
            if (!row.person) { message = "Nhập tên cho " + row.modelData; return }
            mapping[row.modelData] = row.person
        }
        if (!Object.keys(mapping).length) { message = "Chọn mẫu cần lưu."; return }
        running = true
        host.store.run("identity",{series:series.text.trim(),confirm:mapping,samples:response.samples},"")
    }
    function run(file) { submit(file, false) }
    function submit(file, previewOnly) {
        if (task === "translate" && !saveStyle()) {
            if (flow.active) flow.finish("Không lưu được yêu cầu văn phong.")
            return
        }
        running = true
        startedAt = Date.now()
        elapsed = 0
        exportPercent = -1
        translationStatus = ""
        const requestTask = previewOnly ? "preview" : combinedScan ? "hybrid" : task
        const modelLabel = ["stt","hybrid"].includes(requestTask) ? " · " + recognizer.currentText : ""
        logLine("Bắt đầu · " + names[tasks.indexOf(requestTask)] + modelLabel)
        response = {}
        message = "Đang xử lý…"
        const useMemory = task === "translate" && selectedProvider > 0 && host.memory.translationEnabled
        const styleId = (effectivePreset === "general_default" ? "" : " · " + effectivePreset)
            + (styleText.trim() ? " · " + Qt.md5(styleText.trim()) : "")
        const prefix = codes[sourceBox.currentIndex] + " → " + codes[targetBox.currentIndex+1] + styleId + ":"
        const pairs = []
        const ocr = requestTask === "ocr" && host.memory.ocrEnabled
        const lookup = ocr ? "OCR " + codes[sourceBox.currentIndex] + ":" : prefix
        if (useMemory || ocr) {
            const saved = host.store.readMemory()
            for (const key of Object.keys(saved)) {
                if (key.startsWith(lookup)) pairs.push([key.slice(lookup.length),saved[key]])
            }
        }
        host.store.run(requestTask,{series:series.text.trim(),runId:flow.active ? flow.runId : "",translationPreset:effectivePreset,memoryPrefix:prefix,learnTranslation:useMemory, pairs:pairs, shareExamples:host.memory.shareExamples, source:codes[sourceBox.currentIndex],target:codes[targetBox.currentIndex+1],
            dialogueRoles:requestTask === "context" && rolesBox.checked,
            exportFolder:requestTask === "export" ? exportFolder : "",
            filterLogo:logoBox.checked,smartOCR:smartBox.checked,
            ocrChunks:[0,1,2,5,10,20,30,40][chunkBox.currentIndex],
            ocrQuality:["fast","balanced","standard","adaptive"][qualityBox.currentIndex],
            rescan:!flow.active && (task === "stt" ? rescanSpeech.checked : rescanBox.checked),
            region:["bottom","top","full","custom"][regionIndex],ocrRect:regionIndex===3 ? host.workspace.ocrRect : [],ai:selectedProvider!==0,
            provider:jobs.analysis || task==="translate" ? jobs.providerId : "",
            useSavedKey:(jobs.analysis || task==="translate") && savedKey && !sessionKey.trim(),
            key:jobs.analysis || task==="translate" ? sessionKey.trim() : "",model:chosenModel,base:preset ? "" : customUrl.trim(),style:task==="translate" ? styleText.trim() : "",
            seconds:(secondsBox.currentIndex+1)*60,duration:host.playerView.duration,position:host.playerView.position,
            originalVolume:flow.active && flow.includeVoice ? flow.sourceVolume : original.value,musicVolume:music.value,voiceVolume:flow.active ? 1 : dub.value,
            music:!file && musicFile.toString() ? decodeURIComponent(musicFile.toString().replace(/^file:\/\/\//,"")) : "",
            aspect:aspectBox.currentText,fit:["fit","blur","fill"][fitBox.currentIndex],
            fps:[0,24,25,30,50,60,90,120][fpsBox.currentIndex],
            interpolate:interpolateBox.checked && fpsBox.currentIndex > 0,
            mirror:!file && !!host.workspace.mirror,
            asr:["sensevoice","base","small","medium","large-v3-turbo"][recognizer.currentIndex],
            diarize:diarize.checked,sync:["off","smart","timeline","force"][syncBox.currentIndex],
            engine:engineBox.currentIndex ? "vieneu" : "omnivoice",voiceLabel:voiceLabel.text,transcript:transcript.text,
            name:host.voiceIds[voiceBox.currentIndex] || "",speed:speedBox.value/100,
            enhance:["standard","advanced","anime","general","temporal"][enhancement.currentIndex],
            aiScale:[4,2][aiScale.currentIndex], aiDevice:["auto","cpu","gpu"][jobSettings.preferredAiDevice],precision:half.checked && half.enabled ? "fp16" : "fp32",
            encoder:encoder.currentIndex ? "nvenc" : "cpu", compression:["balanced","high","small"][compression.currentIndex],
            denoise:denoise.value, height:[0,720,1080,1440,2160,4320][resolutionBox.currentIndex],
            voice:(flow.active ? flow.includeVoice : mix.checked) && !file ? (host.workspace.voicePath || "") : ""}, file || "")
    }
    property var currentExport: null
    function next() {
        if (!queue.length || stopping) { running=false; return }
        const item = queue[0]
        currentExport = item
        queue = queue.slice(1)
        run(item.file)
    }
    function processMemory(data) {
        if (!data.cues?.length || data.error) return
        if (task === "translate" && data.learned?.length && host.memory.translationEnabled) {
            const entries = host.store.readMemory()
            const changes = []
            for (const item of data.learned) {
                if (!entries[item.key]) changes.push({key:item.key,before:"",after:item.text})
            }
            if (changes.length && host.memory.write(changes)) logLine("Đã ghi nhớ " + changes.length + " bản dịch AI")
        }
    }
    function applySuggestions() {
        const rows = host.savedLayers.slice()
        const track = response.sourceTrack
        if (host.lockedTrack(track)) { message = "Dòng phụ đề đang khóa."; return }
        const ids = rows.map((r,i)=>i).filter(i=>rows[i].kind===0 && rows[i].shown && host.trackOf(rows[i])===track)
            .sort((a,b)=>rows[a].begin-rows[b].begin)
        let first = -1
        for (const item of response.suggestions) {
            const i = ids[item.index], r = rows[i]
            if (!r || r.locked || r.dialogueConfirmed || r.caption !== item.caption ||
                r.begin !== item.begin || r.finish !== item.finish || (r.speaker || "") !== item.previousSpeaker) continue
            const suggestion = JSON.stringify({speaker:item.speaker,listener:item.listener,relationship:item.relationship})
            rows[i] = Object.assign({},r,{roleSuggestion:suggestion})
            if (first < 0) first = i
        }
        if (first < 0) { message = "Phụ đề đã thay đổi. Hãy phân tích lại."; return }
        if (host.commitLayers(rows)) { close(); host.choose(first,true) }
    }
    function applyCues(automatic = false) {
        const rows = host.savedLayers.slice()
        if (task==="translate" || task==="shorten" || task==="speakers") {
            const originals = []
            const source = response.sourceTrack ?? host.sourceTrack(task)
            const next = Math.max(3,...host.subtitleIds,...Object.keys(host.workspace.hiddenTracks || {}).map(Number),
                                  ...Object.keys(host.workspace.lockedTracks || {}).map(Number)) + 1
            rows.forEach((row, index) => {
                if (row.kind === 0 && row.shown && host.trackOf(row)===source) originals.push(index)
            })
            originals.sort((a, b) => rows[a].begin - rows[b].begin)
            if (originals.length!==response.cues.length) return
            originals.forEach((index,i) => {
                const r = rows[index]
                if (task === "translate") {
                    const step = Math.max(0.09, r.ph || 0.15)
                    const slotsBelow = Math.floor((1-r.py-step+0.001)/step)
                    const level = host.subtitleIds.length
                    const y = level <= slotsBelow ? r.py+level*step : Math.max(0,r.py-(level-Math.max(0,slotsBelow))*step)
                    rows.push(Object.assign({},r,{subtitleTrack:next,language:response.language || codes[targetBox.currentIndex+1],
                        original:response.cues[i].sourceCaption || r.caption,caption:response.cues[i].text,sourceType:"translation",locked:false,
                        translationRun:response.translationRun || "",translationIndex:i,apiMode:!!response.cues[i].apiMode,
                        draftCaption:response.cues[i].text,translationStyleId:response.translationPreset || "",
                        translationSource:response.sourceLanguage || "",shareEligible:!!response.shareEligible && host.trainingConsent.sharingAllowed,
                        py:y,memoryKey:response.cues[i].memoryKey || ""}))
                    return
                }
                if (r.locked || host.lockedTrack(source)) return
                if (task==="speakers") {
                    rows[index] = Object.assign({},r,host.speakerFields(r,response.cues[i].speaker || r.speaker || ""))
                    return
                }
                rows[index] = Object.assign({}, r,{original:r.original||r.caption,caption:response.cues[i].text,
                    sourceType:"edited",memoryKey:response.cues[i].memoryKey || ""})
            })
        } else {
            for (const c of response.cues) {
                const begin = Math.max(0,Math.round(c.start*1000))
                const finish = Math.min(host.playerView.duration,Math.round(c.end*1000))
                if (finish<=begin || !c.text) continue
                rows.push({kind:0,begin:begin,finish:finish,caption:c.text,sourceType:response._task || task,memoryKey:c.memoryKey || "",original:c.original||"",asset:"",px:0.1,py:0.75,pw:0.8,ph:0.18,
                    strength:100,tint:"#ffffff",size:5,shown:true,speaker:c.speaker||""})
            }
        }
        const profiles = Object.assign({},host.workspace.profiles || {})
        let changed = false
        for (const c of response.cues) {
            if (c.speaker && !profiles[c.speaker]) {
                profiles[c.speaker]={name:c.speaker,relations:{}}
                changed=true
            }
        }
        if (changed) {
            const ws=Object.assign({},host.workspace,{profiles:profiles})
            if (!host.store.saveContext(ws)) return
            host.workspace=ws
        }
        if (!host.commitLayers(rows)) return
        if (!automatic) {
            host.selectTool(4)
            close()
        }
        return true
    }
    Connections {
        target: jobs.host.store
        ignoreUnknownSignals: true
        function onApiKeyFinished(requestId, ok, saved) {
            if (requestId !== jobs.vaultRequest) return
            const action = jobs.vaultAction
            jobs.vaultAction = ""
            if (!ok) {
                jobs.vaultMessage = "Không mở được kho khóa. Bạn vẫn có thể nhập key cho phiên này."
                return
            }
            jobs.savedKey = saved
            if (action !== "status") {
                jobs.sessionKey = ""
                jobs.checkMessage = ""
                jobs.vaultMessage = saved ? "Đã lưu trên máy này" : "Đã xóa key đã lưu"
            }
        }
        function onMetrics(message) { if (jobs.running) jobs.metricsText = message }
        function onProgress(message) {
            if (!jobs.running) return
            jobs.message = message
            if (jobs.task === "translate") {
                if (message === "Đang phân tích ngữ cảnh trước khi dịch") jobs.translationStatus = message
                const counts = /^(?:Đang dịch câu .* · )?Đã dịch (\d+)\/(\d+) câu/.exec(message)
                if (counts && Number(counts[2]) > 0) {
                    jobs.translationStatus = message
                    jobs.exportPercent = Math.floor(100 * Number(counts[1]) / Number(counts[2]))
                }
            } else {
                const match = /(?:^|\s)(\d{1,3})(?:\.\d+)?%/.exec(message)
                if (match && Number(match[1]) <= 100) jobs.exportPercent = Number(match[1])
            }
            jobs.logLine(message, jobs.task !== "translate")
        }
        function onCompleted(data) {
            if (!jobs.running) return
            if (jobs.checking) {
                jobs.checking = false
                jobs.running = false
                jobs.checkPassed = !data.error && !!data.message
                jobs.checkMessage = data.error || data.message || "Không nhận được phản hồi."
                jobs.logLine(jobs.checkMessage)
                return
            }
            if (data.confirmed) {
                const profiles = Object.assign({},jobs.host.workspace.profiles || {})
                for (const id of Object.keys(data.confirmed))
                    profiles[id] = Object.assign({relations:{}}, profiles[id] || {}, {name:data.confirmed[id]})
                const ws = Object.assign({},jobs.host.workspace,{profiles:profiles,seriesTitle:series.text.trim()})
                if (jobs.host.store.saveContext(ws)) jobs.host.workspace = ws
                else data.message += " Không lưu được tên vào dự án."
            }
            jobs.processMemory(data)
            jobs.response = data
            if (jobs.task==="clone" && data.message) jobs.host.store.refreshVoices()
            jobs.message = data.error || data.message || data.path || (data.region ? "Đã tìm thấy vùng chữ" : data.report ? "" : data.cues?.length + " câu")
            jobs.elapsed = Math.floor((Date.now()-jobs.startedAt)/1000)
            jobs.logLine((data.error ? "Lỗi · " : "Xong · ") + jobs.names[jobs.tasks.indexOf(jobs.task)] + " · " + jobs.elapsed + " giây · " + jobs.message)
            if (data.licenseRequired) {
                if (jobs.currentExport) jobs.queue = [jobs.currentExport].concat(jobs.queue)
                jobs.currentExport = null
                jobs.running = false
                if (flow.active) flow.complete(data)
                jobs.host.license.prompt(data.error)
                return
            }
            jobs.currentExport = null
            if (flow.active) {
                flow.complete(data)
                return
            }
            if (data.summary) {
                const ws = Object.assign({},jobs.host.workspace,{summary:data.summary,summaryId:data.summaryId})
                if (jobs.host.store.saveContext(ws)) jobs.host.workspace = ws
            }
            if (jobs.task==="voice" && data.path) {
                const updated = Object.assign({},jobs.host.workspace,{voicePath:data.path,voiceSettings:data.voiceSettings})
                if (jobs.host.store.saveContext(updated)) {
                    jobs.host.workspace = updated
                    jobs.logLine("Đã gắn giọng dịch vào video xem trước và bật trộn khi xuất MP4.")
                } else jobs.logLine("Đã tạo WAV nhưng không lưu được giọng vào dự án.")
            }
            if (data._task==="preview" && data.url && !data.error) jobs.exportPercent = 100
            if (jobs.task==="export" && data._task!=="preview") {
                jobs.finished = jobs.finished.concat([jobs.message])
                if (jobs.queue.length && !jobs.stopping) { Qt.callLater(jobs.next); return }
            }
            jobs.running = false
        }
    }
    Files.FileDialog {
        id: srtPicker
        nameFilters: ["Phụ đề (*.srt)"]
        onAccepted: jobs.run(selectedFile)
    }
    Files.FileDialog {
        id: mediaPicker
        nameFilters: ["mux","clone"].includes(jobs.task) ? ["Âm thanh (*.mp3 *.wav *.flac *.ogg *.m4a *.aac)"] : ["Video (*.mp4 *.mov *.mkv *.avi *.webm)"]
        onAccepted: jobs.run(selectedFile)
    }
    contentItem: RowLayout {
        spacing: 16
        ColumnLayout {
            Layout.preferredWidth: 190
            Layout.fillHeight: true
            ComboBox {
                objectName: "jobCategory"
                Layout.fillWidth: true
                Accessible.name: "Nhóm công cụ"
                enabled: !jobs.running
                model: jobs.groups.map(g=>g.name)
                currentIndex: jobs.groupIndex
                onActivated: index => {
                    if (index !== jobs.groupIndex) jobs.showTask(jobs.groups[index].items[0])
                }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
            ListView {
                id: jobList
                objectName: "jobMenu"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                model: jobs.menuItems
                currentIndex: jobs.menuItems.indexOf(jobs.task)
                ScrollBar.vertical: ScrollBar {}
                delegate: Button {
                    id: option
                    required property string modelData
                    objectName: "job_" + modelData
                    width: jobList.width - 8
                    height: 38
                    enabled: !jobs.running
                    highlighted: jobs.task === modelData
                    text: jobs.names[jobs.tasks.indexOf(modelData)]
                    onClicked: jobs.showTask(modelData)
                    background: Rectangle {
                        radius: 6
                        color: option.highlighted ? Theme.accentSoft : option.hovered ? Theme.border : Theme.panelRaised
                        Rectangle { visible: option.highlighted; width: 3; height: 22; anchors.verticalCenter: parent.verticalCenter; radius: 2; color: Theme.accent }
                    }
                    contentItem: Label {
                        leftPadding: 8
                        verticalAlignment: Text.AlignVCenter
                        color: Theme.text
                        font.bold: option.highlighted
                        text: option.text
                        elide: Text.ElideRight
                    }
                }
                footer: Button {
                    objectName: "jobAdvanced"
                    width: jobList.width - 8
                    visible: !!jobs.group?.advanced
                    height: visible ? 36 : 0
                    enabled: !jobs.running
                    flat: true
                    text: jobs.expanded ? "▴  Thu gọn" : "▾  Nâng cao"
                    onClicked: jobs.expanded = !jobs.expanded
                }
            }
            Button { Layout.fillWidth: true; text: "Nhật ký lớn"; onClicked: jobs.host.openLog() }
            Button { Layout.fillWidth: true; enabled: !jobs.checking; text: jobs.running ? "Ẩn" : "Đóng"; onClicked: jobs.running ? jobs.host.minimizeJob(jobs) : jobs.close() }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10
            Label { text: jobs.names[jobs.tasks.indexOf(jobs.task)]; font.pixelSize: 18; font.bold: true }
            ScrollView {
                id: options
                visible: !jobs.exporting
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(fields.implicitHeight, Math.max(90, jobs.height-(jobs.running && !jobs.checking ? 430 : 225)))
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                id: fields
                readonly property var owner: jobs
                enabled: !jobs.running
                width: options.availableWidth - 12
                Label { visible: jobs.task === "export"; text: "Nơi lưu video"; font.bold: true }
                ExportFolder { visible: fields.owner.task === "export"; jobs: fields.owner }
                ColumnLayout {
                    visible: jobs.task === "dictionary"
                    Layout.fillWidth: true
                    Label { text: "Mỗi dòng một từ = cách đọc. Chỉ áp dụng khi tạo giọng trong dự án này."; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    TextArea {
                        id: dictionary
                        Layout.fillWidth: true
                        Layout.minimumHeight: 160
                        wrapMode: TextEdit.Wrap
                        placeholderText: "AI = ây ai\nOpenAI = ô pen ây ai"
                    }
                }
                ColumnLayout {
                    visible: jobs.task === "identity"
                    Layout.fillWidth: true
                    Label {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        text: "Phân vai thoại trước. Dùng cùng tên bộ phim ở các tập. Chọn và xác nhận để lưu mẫu giọng trên máy và cập nhật tên trong dự án."
                    }
                    TextField {
                        id: series
                        Layout.fillWidth: true
                        placeholderText: "Tên bộ phim"
                        onTextEdited: jobs.response = ({})
                    }
                    Repeater {
                        id: voices
                        model: Object.keys(jobs.response.matches || {})
                        delegate: RowLayout {
                            required property string modelData
                            readonly property var match: jobs.response.matches?.[modelData] || ({})
                            readonly property bool selected: choose.checked
                            readonly property string person: personName.text.trim()
                            Layout.fillWidth: true
                            CheckBox { id: choose; text: modelData }
                            TextField {
                                id: personName
                                Layout.fillWidth: true
                                placeholderText: "Tên nhân vật"
                                text: match.character || jobs.host.workspace.profiles?.[modelData]?.name || ""
                            }
                            Label { text: match.character ? (match.status === "good" ? "Khớp " : "Cần duyệt ") + Number(match.score).toFixed(2) : "Chưa khớp" }
                        }
                    }
                    Button { visible: voices.count > 0; text: "Xác nhận và lưu mẫu đã chọn"; onClicked: jobs.confirmVoices() }
                }
                TranslationStyle { jobs: fields.owner; visible: fields.owner.task === "translate"; compact: true }
                RowLayout {
                    visible: ["ocr","stt","translate","hybrid","context","voice"].includes(jobs.task)
                    ComboBox { id: sourceBox; objectName: "sourceLanguage"; Layout.fillWidth: true; visible: ["ocr","stt","translate","hybrid","context"].includes(jobs.task); model: jobs.languages }
                    Label { visible: jobs.task === "translate" || jobs.task === "context"; text: "→" }
                    ComboBox { id: targetBox; Layout.fillWidth: true; visible: ["translate","context","voice"].includes(jobs.task); model: jobs.languages.slice(1); currentIndex: 2 }
                }
                RowLayout {
                    visible: jobs.task==="ocr" || jobs.task==="hybrid"
                    Label { text: "Chế độ OCR" }
                    ComboBox { id: qualityBox; Layout.fillWidth: true; model: jobs.qualityNames }
                    CheckBox { id: rescanBox; text: "Quét lại từ đầu" }
                }
                RowLayout {
                    visible: jobs.task==="ocr" || jobs.task==="hybrid"
                    Label { text: "OCR song song · 10 giây/đoạn" }
                    ComboBox {
                        id: chunkBox
                        objectName: "ocrChunks"
                        Layout.fillWidth: true
                        model: ["Tự động", "Tắt", "2 đoạn", "5 đoạn", "10 đoạn", "20 đoạn", "30 đoạn", "40 đoạn"]
                        ToolTip.visible: hovered
                        ToolTip.text: "Dùng CUDA. Số đoạn chạy cùng lúc tùy RAM và VRAM trống."
                    }
                }
                Label {
                    visible: regionBox.visible && qualityBox.currentIndex === 0
                    text: "Chữ nhỏ hoặc bị thiếu? Chọn Cân bằng hoặc Tiêu chuẩn."
                    color: Theme.muted
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                }
                RowLayout {
                    visible: regionBox.visible
                    CheckBox { id: logoBox; checked: true; text: "Lọc logo kênh cố định và di động" }
                    CheckBox {
                        id: smartBox
                        objectName: "smartOCR"
                        visible: qualityBox.currentIndex === 1 || qualityBox.currentIndex === 2
                        checked: true
                        text: "OCR thông minh"
                        ToolTip.visible: hovered
                        ToolTip.text: "Kiểm tra nhanh khi chữ lặp lại. Quét đủ độ phân giải nếu kết quả khác."
                    }
                }
                CheckBox { id: rescanSpeech; visible: jobs.task === "stt"; text: "Nhận dạng lại từ đầu" }
                RowLayout {
                    visible: jobs.task==="ocr" || jobs.task==="hybrid"
                    Layout.fillWidth: true
                    ComboBox {
                        id: regionBox
                        Layout.fillWidth: true
                        model: ["Phía dưới","Phía trên","Toàn khung hình","Tùy chọn"]
                        currentIndex: jobs.regionIndex
                        onActivated: index => { jobs.selectRegion(index); currentIndex = Qt.binding(() => jobs.regionIndex) }
                    }
                    Button { text: jobs.regionIndex===3 ? "Chỉnh vùng" : "Chọn vùng trên video"; onClicked: areaDialog.open() }
                }
                RowLayout {
                    visible: ["ocr","stt","hybrid"].includes(jobs.task)
                    CheckBox {
                        id: useSpeech
                        objectName: "ocrWithSpeech"
                        visible: jobs.task === "ocr"
                        text: "Kết hợp STT"
                    }
                    Label { text: "Model STT" }
                    ComboBox {
                        id: recognizer
                        objectName: "jobRecognizer"
                        Accessible.name: "Model STT"
                        Layout.fillWidth: true
                        model: ["SenseVoice","Whisper Base","Whisper Small","Whisper Medium","Whisper Large v3 Turbo"]
                        onActivated: if (jobs.task === "ocr") useSpeech.checked = true
                    }
                    CheckBox { id: diarize; visible: jobs.task==="stt"; text: "Phân vai · Nemotron" }
                }
                CheckBox {
                    id: rolesBox
                    objectName: "dialogueRoles"
                    visible: jobs.task === "context"
                    text: "Gợi ý người nói, người nghe và quan hệ từng câu"
                    onToggled: { jobs.response = {}; jobs.message = "" }
                }
                Label {
                    visible: rolesBox.visible && rolesBox.checked
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    color: Theme.muted
                    text: "Dùng phụ đề gốc và hồ sơ nhân vật của dự án. Thêm ít nhất hai nhân vật hoặc phân vai trước. Chỉ dùng gợi ý sau khi bạn xác nhận."
                }
                ComboBox {
                    id: provider
                    Layout.fillWidth: true
                    visible: jobs.task==="translate" || jobs.analysis
                    objectName: "aiProvider"
                    model: jobs.providerLabels
                    currentIndex: jobs.selectedProvider
                    displayText: jobs.analysis && currentIndex === 0 ? "AI mặc định" : currentText
                    onActivated: jobs.switchProvider(currentIndex)
                }
                ApiFields {
                    jobs: fields.owner
                    visible: provider.visible && fields.owner.testable
                }
                Button {
                    visible: ["translate","ocr"].includes(jobs.task)
                    text: "Bộ nhớ OCR và bản dịch"
                    onClicked: jobs.host.memory.open()
                }

                ComboBox { id: secondsBox; visible: jobs.task==="recap"; model: ["60 giây","120 giây","180 giây"] }
                Label { visible: provider.visible; text: "Gửi phụ đề và ngữ cảnh tới dịch vụ đã chọn."; wrapMode: Text.Wrap; Layout.fillWidth: true }
                ComboBox {
                    id: voiceBox
                    visible: jobs.task==="voice"
                    Layout.fillWidth: true
                    model: jobs.host.voiceLabels
                    onModelChanged: currentIndex = Math.max(0,jobs.host.voiceIds.indexOf("ngochuyen"))
                }
                ComboBox { id: syncBox; visible: jobs.task==="voice"; Layout.fillWidth: true; model: ["Tốc độ tự nhiên","Đồng bộ thông minh","Ưu tiên dòng thời gian","Ép vừa thời lượng"] }
                ColumnLayout {
                    visible: jobs.task==="clone"
                    Layout.fillWidth: true
                    ComboBox { id: engineBox; model: ["OmniVoice","VieNeu"] }
                    TextField { id: voiceLabel; Layout.fillWidth: true; placeholderText: "Tên giọng" }
                    TextField { id: transcript; Layout.fillWidth: true; placeholderText: "Lời đọc chính xác trong tệp mẫu" }
                    Label { text: "Chọn mẫu được phép sử dụng, tối đa 30 giây." }
                }
                SpinBox { id: speedBox; visible: jobs.task==="voice"; from: 70; to: 180; value: 100; stepSize: 5; textFromValue: v => v+"%" }
                Label {
                    visible: ["draft","split","join","mux"].includes(jobs.task)
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: jobs.task==="draft" ? "Thử nghiệm · Chữ và phụ đề có thể sửa. Các lớp khác được gộp vào video nền."
                        : jobs.task==="split" ? "Mỗi đoạn trên dòng thời gian sẽ thành một tệp MP4 gốc riêng."
                        : jobs.task==="join" ? "Nối video đã chọn vào cuối bản cắt gốc." : "Thay âm thanh bản cắt gốc bằng tệp đã chọn."
                }
                ComboBox { id: resolutionBox; Layout.fillWidth: true; visible: jobs.outputSettings; model: ["H.264 · Kích thước gốc","720p","1080p","2K · 1440p","4K · 2160p","8K · 4320p · HEVC"] }
                Label { visible: jobs.outputSettings; text: "Đầu ra  " + jobs.pixels; font.bold: true }
                Label { visible: jobs.outputSettings; text: "Tăng cường chất lượng video" }
                ComboBox {
                    id: enhancement
                    objectName: "enhancementMode"
                    visible: jobs.outputSettings
                    Layout.fillWidth: true
                    model: ["Tiêu chuẩn","Nâng cao · Lanczos","AI Anime","AI người thật","AI Anime đa khung hình · thử nghiệm"]
                }
                RowLayout {
                    visible: jobs.outputSettings && enhancement.currentIndex===1
                    Label { text: "Giảm nhiễu " + denoise.value }
                    Slider { id: denoise; from: 0; to: 8; value: 2; stepSize: 1; snapMode: Slider.SnapAlways; Layout.fillWidth: true }
                }
                RowLayout {
                    visible: jobs.outputSettings && enhancement.currentIndex>=2
                    ComboBox {
                        id: aiDevice
                        objectName: "aiDeviceMode"
                        Layout.fillWidth: true
                        model: ["AI · Tự động", "AI · CPU", "AI · GPU"]
                        currentIndex: jobSettings.preferredAiDevice
                        delegate: ItemDelegate {
                            required property string modelData
                            required property int index
                            width: aiDevice.width
                            text: modelData
                            enabled: index !== 2 || !!jobs.hardware.gpu
                            highlighted: aiDevice.highlightedIndex === index
                        }
                        onActivated: {
                            if (currentIndex === 2 && !jobs.hardware.gpu) currentIndex = jobSettings.preferredAiDevice
                            else jobSettings.preferredAiDevice = currentIndex
                        }
                    }
                    ComboBox { id: aiScale; model: ["Tối đa ×4","Tối đa ×2"] }
                    CheckBox { id: half; enabled: aiDevice.currentIndex!==1 && !!jobs.hardware.fp16; text: "FP16" }
                }
                Label {
                    visible: jobs.outputSettings && enhancement.currentIndex>=2
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    color: Theme.muted
                    text: (aiDevice.currentIndex===1 ? "Đã chọn CPU" :
                           jobs.hardware.gpu ? "Dùng GPU · "+jobs.hardware.gpu :
                           (aiDevice.currentIndex===2 ? "GPU chưa sẵn sàng · " : "Tự động dùng CPU · ")+(jobs.hardware.reason || "Đang kiểm tra GPU…")) + "\nReal-ESRGAN ×4 · Tải trong Tài nguyên → Tăng nét. AI có thể tạo chi tiết sai."
                }
                RowLayout {
                    visible: jobs.outputSettings && jobs.task!=="frame"
                    ComboBox { id: compression; Layout.fillWidth: true; model: ["Cân bằng","Nét cao","Tệp nhỏ"] }
                    ComboBox {
                        id: encoder
                        Layout.fillWidth: true
                        readonly property string codec: resolutionBox.currentIndex === 5 ? "H.265" : "H.264"
                        model: jobs.hardware.nvenc ? ["CPU · "+codec,"NVIDIA · NVENC "+codec] : ["CPU · "+codec]
                    }
                }
                Label {
                    visible: jobs.task === "export" && !jobs.host.license.active
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    color: Theme.muted
                    text: "Miễn phí đến 10 phút sau khi cắt. Video dài hơn cần PRO."
                }
                Button {
                    visible: jobs.task==="export" && !flow.active
                    enabled: !jobs.running
                    text: "Xem thử 5 giây tại vị trí phát"
                    onClicked: jobs.submit("",true)
                }
                RowLayout {
                    visible: jobs.media && jobs.task!=="mixdown"
                    ComboBox { id: aspectBox; Layout.fillWidth: true; model: ["Tỉ lệ gốc","16:9","9:16","1:1","4:5"] }
                    ComboBox { id: fitBox; enabled: aspectBox.currentIndex>0; Layout.fillWidth: true; model: ["Vừa khung · nền đen","Vừa khung · nền mờ","Cắt đầy khung"] }
                }
                RowLayout {
                    visible: jobs.media
                    ComboBox { id: fpsBox; model: ["FPS gốc","24 FPS","25 FPS","30 FPS","50 FPS","60 FPS","90 FPS","120 FPS"] }
                    CheckBox { text: "Lật ngang"; checked: !!jobs.host.workspace.mirror; enabled: !jobs.host.lockedTrack(0); onToggled: jobs.host.flip("mirror") }
                    Button { text: "Thêm nhạc"; onClicked: musicPicker.open() }
                    Button { text: "Bỏ nhạc"; enabled: !!jobs.musicFile.toString(); onClicked: jobs.musicFile="" }
                }
                CheckBox {
                    id: interpolateBox
                    visible: jobs.outputSettings
                    enabled: fpsBox.currentIndex > 0
                    checked: true
                    text: enabled ? "Nội suy AI · RIFE khi tăng FPS" : "Nội suy AI · Chọn FPS cao hơn nguồn"
                    ToolTip.visible: hovered
                    ToolTip.text: "Tạo khung hình trung gian trước khi tăng nét. Lần đầu tải mô hình 22,7 MB."
                }
                Label { visible: jobs.media && !!jobs.musicFile.toString(); text: jobs.musicFile.toString(); elide: Text.ElideMiddle; Layout.fillWidth: true }
                GridLayout {
                    visible: jobs.media
                    columns: 3
                    Label { text: "Âm gốc" }
                    Slider { id: original; Layout.fillWidth: true; value: 1 }
                    Label { text: Math.round(original.value*100)+"%" }
                    Label { text: "Nhạc nền" }
                    Slider { id: music; Layout.fillWidth: true; value: 0.3 }
                    Label { text: Math.round(music.value*100)+"%" }
                    Label { text: "Giọng đọc" }
                    Slider { id: dub; Layout.fillWidth: true; value: 1 }
                    Label { text: Math.round(dub.value*100)+"%" }
                }
                CheckBox { id: mix; visible: jobs.media && !!jobs.host.workspace.voicePath && !jobs.queue.length; text: "Trộn giọng đọc đã tạo với âm thanh gốc" }
                RowLayout {
                    visible: jobs.task==="export"
                    ComboBox {
                        id: projectBox
                        Layout.fillWidth: true
                        textRole: "name"
                        model: jobs.host.store?.recent || []
                    }
                    Button {
                        text: "+ Hàng đợi"
                        enabled: projectBox.currentIndex>=0
                        onClicked: jobs.queue = jobs.queue.concat([projectBox.model[projectBox.currentIndex]])
                    }
                    Button { enabled: jobs.queue.length>0; text: "Bỏ hết"; onClicked: jobs.queue=[] }
                }
            }
            }
            ScrollView {
                visible: !!jobs.response.report && !jobs.checking
                Layout.fillWidth: true
                Layout.fillHeight: true
                TextArea { id: report; text: jobs.response.report || ""; textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap }
            }
            LogBox {
                jobs: fields.owner
                visible: jobs.running && !jobs.checking
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
            ListView {
                visible: !jobs.running && !jobs.response.report
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: jobs.task==="export" ? jobs.finished.concat(jobs.queue.map(p=>p.name)) : (jobs.response.suggestions || jobs.response.cues || [])
                delegate: Label {
                    width: ListView.view.width
                    wrapMode: Text.WrapAnywhere
                    padding: 5
                    textFormat: Text.PlainText
                    text: typeof modelData==="string" ? modelData : jobs.response.suggestions
                        ? (modelData.index+1)+"   "+(jobs.host.workspace.profiles?.[modelData.speaker]?.name || modelData.speaker)
                          +" → "+(jobs.host.workspace.profiles?.[modelData.listener]?.name || modelData.listener)
                          +"   "+modelData.relationship+"\n"+modelData.caption
                        : (index+1)+"    "+modelData.text
                }
                ScrollBar.vertical: ScrollBar {}
            }
            Label { Layout.fillWidth: true; text: jobs.running && jobs.task === "translate" && jobs.translationStatus ? jobs.translationProgress : jobs.message; font.pixelSize: jobs.exporting ? 17 : 14; font.bold: jobs.exporting; color: jobs.response.error ? "#ff9999" : Theme.text; wrapMode: Text.WrapAnywhere; maximumLineCount: 3; elide: Text.ElideRight }
            ProgressBar {
                Layout.fillWidth: true
                Layout.preferredHeight: jobs.exporting ? 14 : 7
                visible: jobs.running
                indeterminate: jobs.exportPercent < 0
                from: 0
                to: 100
                value: Math.max(0, jobs.exportPercent)
            }
            RowLayout {
                Layout.fillHeight: false
                Button {
                    visible: jobs.running
                    text: "Hủy tác vụ"
                    onClicked: { jobs.stopping=true; jobs.host.store.cancel() }
                }
                Button { visible: jobs.running && jobs.queue.length>0; text: "Dừng sau video này"; onClicked: jobs.stopping=true }
                Button {
                    visible: !!jobs.response.region
                    readonly property bool groupBlur: jobs.host.allEffects && jobs.host.blurEffects.length > 0
                    readonly property bool editBlur: jobs.host.currentLayer?.kind === 1 && !jobs.host.currentLayer.locked
                    text: groupBlur || editBlur ? "Cập nhật vùng làm mờ" : "Tạo lớp làm mờ"
                    onClicked: {
                        const r = jobs.response.region
                        const rect = {px:r[0],py:r[1],pw:r[2],ph:r[3]}
                        if (groupBlur) jobs.host.changeEffects(rect,true)
                        else {
                            if (!editBlur) {
                                jobs.host.addLayer(1,"")
                                rect.begin = 0
                            }
                            jobs.host.layers.set(jobs.host.chosen,rect)
                            jobs.host.persist()
                        }
                        jobs.close()
                    }
                }
                Button {
                    visible: !!jobs.response.report && !jobs.checking
                    text: "Lưu vào dự án"
                    onClicked: {
                        const w = Object.assign({},jobs.host.workspace)
                        w[jobs.task==="summary" ? "summaryNotes" : jobs.task] = report.text
                        if (jobs.host.store.saveContext(w)) { jobs.host.workspace=w; jobs.close() }
                    }
                }
                Button {
                    visible: !!jobs.response.url && ["voice","mixdown","audio"].includes(jobs.task)
                    text: sample.playing ? "Dừng" : "Nghe thử"
                    onClicked: { if (sample.playing) sample.stop(); else {sample.source=jobs.response.url;sample.play()} }
                }
                Button { visible: !!jobs.response.url && jobs.response._task==="preview"; text: "Phát thử"; onClicked: Qt.openUrlExternally(jobs.response.url) }
                Button { visible: !!jobs.response.url; text: "Mở thư mục"; onClicked: jobs.host.store.reveal(jobs.response.url) }
                Button { visible: !!jobs.response.suggestions?.length; text: "Xem trên phụ đề"; onClicked: jobs.applySuggestions() }
                Button { visible: !!jobs.response.cues; text: ["translate","shorten","speakers"].includes(jobs.task) ? "Áp dụng" : "Thêm vào phụ đề"; onClicked: jobs.applyCues() }
                Item { Layout.fillWidth: true }
                Button {
                    visible: !jobs.running
                    enabled: (!provider.visible || jobs.keyReady) && (jobs.task!=="clone" || (!!voiceLabel.text.trim() && !!transcript.text.trim()))
                    text: jobs.task==="context" && rolesBox.checked ? "Phân tích từng câu" : jobs.task==="dictionary" ? "Lưu từ điển" : jobs.combinedScan ? "Quét OCR + STT" : jobs.task==="export" && jobs.queue.length ? "Chạy hàng đợi" : jobs.names[jobs.tasks.indexOf(jobs.task)]
                    highlighted: true
                    onClicked: {
                        jobs.stopping=false
                        if (jobs.task==="dictionary") jobs.saveDictionary()
                        else if (jobs.task==="identity" && !series.text.trim()) jobs.message = "Nhập tên bộ phim."
                        else if (jobs.task==="import") srtPicker.open()
                        else if (["join","mux","clone"].includes(jobs.task)) mediaPicker.open()
                        else if (jobs.task==="export" && jobs.queue.length) jobs.next()
                        else jobs.run("")
                    }
                }
            }
        }
    }
}
