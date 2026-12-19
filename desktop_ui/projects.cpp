#include "projects.h"
#include "training.h"
#include "updates.h"
#include <QDir>
#include <QDateTime>
#include <QFutureWatcher>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QSaveFile>
#include <QSettings>
#include <QLockFile>
#include <QStandardPaths>
#include <QUuid>
#include <QtConcurrentRun>
#include <QCryptographicHash>
#include <QDesktopServices>
#include <QTemporaryDir>
#include <QTimer>
#include <QRegularExpression>

static constexpr qint64 maxProjectBytes = 16 * 1024 * 1024;
static QVariantMap readProject(QString path);
static QString root() { return studioWorkspace(); }
static QString codeRoot() {
#ifdef STUDIO_PROTECTED
    return QCoreApplication::applicationDirPath();
#else
    return qEnvironmentVariableIsSet("VIETDUB_WORKSPACE") ? QCoreApplication::applicationDirPath() : root();
#endif
}
static QString pythonExecutable() {
#ifdef Q_OS_WIN
    return root()+"/.venv/Scripts/python.exe";
#else
    return root()+"/.venv/bin/python";
#endif
}

static void prepareWorker(QProcess *process) {
    process->setWorkingDirectory(root());
#ifdef Q_OS_LINUX
    const QString libs = root() + "/bin/studio-cuda-12.8";
    if (QFileInfo::exists(libs + "/complete")) {
        auto env = QProcessEnvironment::systemEnvironment();
        const QString prior = env.value("LD_LIBRARY_PATH");
        env.insert("LD_LIBRARY_PATH", prior.isEmpty() ? libs : libs + ":" + prior);
        process->setProcessEnvironment(env);
    }
#endif
}

static QStringList workerArgs(const QString &argument) {
#ifdef STUDIO_PROTECTED
    return {"-I", "-X", "utf8", "-c",
            "import sys; sys.path.insert(0,sys.argv.pop(1)); import worker; worker.main()",
            codeRoot()+"/desktop_ui", argument};
#else
    return {"-X","utf8",codeRoot()+"/desktop_ui/worker.py",argument};
#endif
}

void Projects::apiKeyAction(int requestId, QVariantMap options) {
    auto process = new QProcess(this);
    prepareWorker(process);
    auto finish = [this, process, requestId]() {
        if (process->property("done").toBool()) return;
        process->setProperty("done", true);
        const auto result = QJsonDocument::fromJson(process->readAllStandardOutput()).object();
        process->deleteLater();
        emit apiKeyFinished(requestId, result["saved"].isBool(), result["saved"].toBool());
    };
    connect(process, &QProcess::finished, this, [finish](int, QProcess::ExitStatus){ finish(); });
    connect(process, &QProcess::errorOccurred, this, [finish](QProcess::ProcessError error){
        if (error == QProcess::FailedToStart) finish();
    });
    process->start(pythonExecutable(), workerArgs("--api-key"));
    process->write(QJsonDocument::fromVariant(options).toJson(QJsonDocument::Compact));
    process->closeWriteChannel();
}

QVariantList Projects::translationPresets() const {
    QFile file(codeRoot()+"/app/translation/prompts/translation_prompt_presets.json");
    if (!file.open(QIODevice::ReadOnly)) return {};
    return QJsonDocument::fromJson(file.readAll()).array().toVariantList();
}

QStringList Projects::voices() const {
    QStringList names;
    for (const auto &v : QDir(root()+"/models/piper").entryList({"*.onnx"},QDir::Files))
        names.append(QFileInfo(v).completeBaseName());
    return names;
}

// Background checks must not occupy the editor's task worker.
void Projects::checkUpdate() {
    auto p = new QProcess(this);
    prepareWorker(p);
    connect(p, &QProcess::finished, this, [this,p](int, QProcess::ExitStatus) {
        const auto info = QJsonDocument::fromJson(p->readAllStandardOutput().trimmed().split('\n').last()).object();
        p->deleteLater();
        if (!info["nextVersion"].toString().isEmpty()) emit updateAvailable(info.toVariantMap());
    });
    connect(p, &QProcess::errorOccurred, p, [p](QProcess::ProcessError e) {
        if (e==QProcess::FailedToStart) p->deleteLater();
    });
    p->start(pythonExecutable(), workerArgs("--check-update"));
    p->write(QCoreApplication::applicationVersion().toUtf8());
    p->closeWriteChannel();
}

void Projects::refreshVoices() {
    auto p = new QProcess(this);
    prepareWorker(p);
    connect(p,&QProcess::finished,this,[this,p](int,QProcess::ExitStatus) {
        const auto data = QJsonDocument::fromJson(p->readAllStandardOutput().trimmed().split('\n').last()).object();
        if (!data.isEmpty()) {
            catalog = data["voices"].toObject().toVariantMap();
            devices = data["devices"].toObject().toVariantMap();
            emit catalogChanged();
        }
        p->deleteLater();
    });
    connect(p,&QProcess::errorOccurred,p,[p](QProcess::ProcessError e) {
        if (e==QProcess::FailedToStart) p->deleteLater();
    });
    p->start(pythonExecutable(),workerArgs("--voices"));
}

void Projects::reveal(QUrl file) {
    if (file.isLocalFile()) QDesktopServices::openUrl(QUrl::fromLocalFile(QFileInfo(file.toLocalFile()).absolutePath()));
}

void Projects::cancel() {
    if (!worker) return;
    worker->setProperty("cancelled",true);
    worker->kill();
}

void Projects::stopSharing() {
    ++sharingRevision;
    uploadQueue.clear();
    if (upload) upload->abort();
}

void Projects::sendNextBatch() {
    if (upload || uploadQueue.isEmpty()) return;
    if (!Training::allowed()) { stopSharing(); return; }
    QNetworkRequest request(QUrl("https://tool.igourmet.io.vn/v1/training/subtitles"));
    request.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
    request.setAttribute(QNetworkRequest::RedirectPolicyAttribute,QNetworkRequest::ManualRedirectPolicy);
    request.setTransferTimeout(15000);
    auto reply = trainingNetwork.post(request,uploadQueue.takeFirst());
    upload = reply;
    connect(reply,&QNetworkReply::finished,this,[this,reply] {
        upload = nullptr;
        reply->deleteLater();
        if (!Training::allowed()) { uploadQueue.clear(); return; }
        const bool ok = reply->error()==QNetworkReply::NoError &&
            reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt()==200 &&
            QJsonDocument::fromJson(reply->readAll()).object().value("ok").toBool();
        if (!ok) {
            uploadQueue.clear();
            emit sharingStatus("Chưa đồng bộ được phụ đề. Video đã xuất vẫn được giữ nguyên.");
            return;
        }
        if (uploadQueue.isEmpty()) emit sharingStatus("Đã đồng bộ phụ đề để xét duyệt.");
        sendNextBatch();
    });
}

void Projects::run(QString task, QVariantMap options, QUrl input) {
    if (task=="license_install") {
        options["workspace"] = root();
        options["updates"] = studioUpdates();
        options["version"] = QCoreApplication::applicationVersion();
    }
    const bool globalTask = task == "license_install" || task == "license_status" || task == "license_activate" || task == "license_update"
        || task == "setup_resources" || task == "check_api" || task == "resources" || task == "download_resource";
    if (worker || pending || (!globalTask && current.isEmpty())) return;
    auto p = worker = new QProcess(this);
    p->setProperty("task", task);
    auto job = globalTask ? QVariantMap{} : current;
    if (task=="export" && !input.isEmpty()) {
        job = readProject(input.toLocalFile());
        if (job.isEmpty()) {
            worker = nullptr;
            p->deleteLater();
            emit completed({{"error","Không mở được dự án trong hàng đợi."}, {"_task",task}});
            return;
        }
    }
    QSettings settings;
    settings.beginGroup("Performance");
    QVariantMap performance;
    for (const auto &key : settings.childKeys()) performance[key] = settings.value(key).toInt();
    job["performance"] = performance;
    job["task"] = task;
    job["options"] = options;
    // Only the Qt parent owns the directory. Each worker still has its own result file.
    const auto runId = options.value("runId").toString();
    if (options.value("automaticPipeline").toBool() && !runId.isEmpty()) {
        if (!pipelineDir || pipelineRun != runId) {
            pipelineRun = runId;
            pipelineDir = QSharedPointer<QTemporaryDir>::create();
        }
        if (pipelineDir->isValid()) job["pipelineDir"] = pipelineDir->path();
    }
    job["input"] = input.toLocalFile();
    if (!globalTask) job["project"] = current["file"].toUrl().toLocalFile();
    auto folder = QSharedPointer<QTemporaryDir>::create();
    if (!folder->isValid()) {
        worker = nullptr;
        p->deleteLater();
        emit completed({{"error","Không tạo được thư mục tạm."}, {"_task",task}});
        return;
    }
    auto result = folder->filePath("result.json");
    prepareWorker(p);
#ifdef PROJECT_TEST
    p->setProcessChannelMode(QProcess::ForwardedErrorChannel);
#else
    p->setStandardErrorFile(QProcess::nullDevice());
#endif
    connect(p,&QProcess::readyReadStandardOutput,this,[this,p]{
        while (p->canReadLine()) {
            auto line = p->readLine();
            if (line.startsWith("STUDIO_METRICS ")) {
                emit metrics(QString::fromUtf8(line.mid(15)).trimmed());
            } else if (line.startsWith("STUDIO_RESOURCE ")) {
                auto data = QJsonDocument::fromJson(line.mid(16).trimmed()).object();
                if (!data.isEmpty()) emit resourceProgress(data.toVariantMap());
            } else if (line.startsWith("STUDIO ")) emit progress(QString::fromUtf8(line.mid(7)).trimmed());
        }
    });
    const auto revision = sharingRevision;
    const bool optedIn = (task=="export" || task=="translate") && Training::allowed();
    const auto exported = task=="export" && optedIn ? job : QVariantMap{};
    auto finish = [this,p,folder,result,revision,optedIn,exported] {
        if (worker != p) return;
        worker = nullptr;
        QFile f(result);
        QVariantMap data;
        if (f.open(QIODevice::ReadOnly)) data = QJsonDocument::fromJson(f.readAll()).toVariant().toMap();
        if (data.isEmpty()) data["error"] = "Không chạy được worker. Kiểm tra Python và mô hình.";
        if (p->property("cancelled").toBool()) data = {{"error","Đã hủy"}};
        data["_task"] = p->property("task").toString();
        if (data.contains("path")) data["url"] = QUrl::fromLocalFile(data["path"].toString());
        if (!data.contains("error") && optedIn && revision==sharingRevision && Training::allowed()) {
            if (data["_task"]=="translate") data["shareEligible"] = true;
            if (!exported.isEmpty() && data.contains("path")) {
                QSet<QString> styles;
                for (const auto &preset: translationPresets()) styles.insert(preset.toMap().value("id").toString());
                uploadQueue.append(Training::batches(exported,styles));
                sendNextBatch();
            }
        }
        p->deleteLater();
        emit completed(data);
    };
    connect(p,&QProcess::finished,this,[finish](int,QProcess::ExitStatus){finish();});
    connect(p,&QProcess::errorOccurred,this,[finish](QProcess::ProcessError e){if(e==QProcess::FailedToStart) finish();});
    p->start(pythonExecutable(),workerArgs(result));
    p->write(QJsonDocument::fromVariant(job).toJson());
    p->closeWriteChannel();
}

static QDir library() {
#ifdef PROJECT_TEST
    return QDir::current();
#else
    return QDir(QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation) + "/Studio");
#endif
}

// A separate file keeps corrections local when project copies are shared.
QVariantMap Projects::readMemory() const {
    QSettings settings(library().filePath("subtitle-memory.ini"), QSettings::IniFormat);
    settings.sync();
    QVariantMap result;
    for (const auto &id : settings.childKeys()) {
        const auto key = QString::fromUtf8(QByteArray::fromBase64(id.toLatin1(), QByteArray::Base64UrlEncoding));
        result.insert(key, settings.value(id).toString());
    }
    return result;
}

bool Projects::updateMemory(QVariantList changes) {
    const auto path = library().filePath("subtitle-memory.ini");
    QLockFile lock(path + ".edit-lock");
    if (!lock.tryLock(300)) return false;
    QSettings settings(path, QSettings::IniFormat);
    settings.sync();
    if (settings.status() != QSettings::NoError) return false;
    auto idFor = [](const QString &key) {
        return QString::fromLatin1(key.toUtf8().toBase64(QByteArray::Base64UrlEncoding | QByteArray::OmitTrailingEquals));
    };
    for (const auto &item : changes) {
        const auto change = item.toMap();
        const auto key = change.value("key").toString();
        const auto id = idFor(key);
        if (key.isEmpty() || settings.value(id).toString() != change.value("before").toString())
            return false;
    }
    for (const auto &item : changes) {
        const auto change = item.toMap();
        const auto id = idFor(change.value("key").toString());
        const auto after = change.value("after").toString();
        if (after.isEmpty()) settings.remove(id);
        else settings.setValue(id, after);
    }
    settings.sync();
    return settings.status() == QSettings::NoError;
}

static QVariantMap readProject(QString path) {
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly) || f.size() > maxProjectBytes) return {};
    auto data = QJsonDocument::fromJson(f.readAll()).object();
    if (data["format"] != "capcap-studio-1" || !data["video"].isString()
        || data["name"].toString().trimmed().isEmpty()) return {};
    return {{"clips",data["clips"].toArray().toVariantList()},
            {"layers",data["layers"].toArray().toVariantList()},
            {"workspace",data["workspace"].toObject().toVariantMap()},
            {"name",data["name"].toString()}, {"video",data["video"].toString()},
            {"duration",data["duration"].toString()}, {"resolution",data["resolution"].toString()},
            {"file",QUrl::fromLocalFile(path)}, {"date",QFileInfo(f).lastModified().toString("dd/MM/yyyy  HH:mm")},
            {"thumb",QUrl::fromLocalFile(library().filePath(QFileInfo(data["image"].toString()).fileName()))}};
}

struct Clip { int start, end; };
extern "C" size_t edit_clips(Clip*, size_t, int, int, size_t, int);

QVariantList Projects::edit(QVariantList rows, int limit, int op, int index, int value) {
    if (pending || current.isEmpty() || rows.isEmpty() || rows.size() > 4096) return {};
    QVector<Clip> buffer(rows.size()+1);
    for (int i=0; i<rows.size(); ++i) {
        auto row = rows[i].toMap();
        buffer[i] = {row.value("start",-1).toInt(),row.value("end",-1).toInt()};
    }
    auto count = edit_clips(buffer.data(),rows.size(),limit,op,index,value);
    if (!count) return {};
    QVariantList result;
    for (size_t i=0; i<count; ++i)
        result.append(QVariantMap{{"start",buffer[i].start},{"end",buffer[i].end}});
    return updateField("clips",result) ? result : QVariantList{};
}

bool Projects::saveLayers(QVariantList layers) {
    if (pending || current.isEmpty()) return false;
    return updateField("layers",layers);
}

bool Projects::saveContext(QVariantMap workspace) {
    return !pending && !current.isEmpty() && updateField("workspace",workspace);
}

bool Projects::saveDubEdit(QVariantList layers, QVariantMap workspace) {
    return !pending && !current.isEmpty() && updateFields({{"layers",layers},{"workspace",workspace}});
}

bool Projects::updateField(QString key, const QVariant &result) {
    return updateFields({{key,result}});
}

bool Projects::updateFields(const QVariantMap &fields) {
    auto path = current["file"].toUrl().toLocalFile();
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) {
        emit failed("Không mở được dự án để lưu.");
        return {};
    }
    auto obj = QJsonDocument::fromJson(file.readAll()).object();
    file.close();
    if (obj["format"] != "capcap-studio-1" || obj["video"].toString()!=current["video"].toString()
        || obj["clips"].toArray()!=QJsonArray::fromVariantList(current["clips"].toList())
        || obj["layers"].toArray()!=QJsonArray::fromVariantList(current["layers"].toList())
        || obj["workspace"].toObject()!=QJsonObject::fromVariantMap(current["workspace"].toMap())) {
        emit failed("Dự án đã thay đổi. Hãy mở lại trước khi chỉnh sửa.");
        return {};
    }
    for (auto it = fields.cbegin(); it != fields.cend(); ++it) obj[it.key()] = QJsonValue::fromVariant(it.value());
    auto bytes = QJsonDocument(obj).toJson();
    QSaveFile out(path);
    if (bytes.size()>maxProjectBytes || !out.open(QIODevice::WriteOnly) || out.write(bytes)!=bytes.size() || !out.commit()) {
        emit failed("Không lưu được thay đổi trên dòng thời gian.");
        return {};
    }
    current.insert(fields);
    emit changed();
    return true;
}

bool Projects::trashProject(QUrl file) {
    const QFileInfo info(file.toLocalFile());
    if (pending || worker || !file.isLocalFile() || !info.isFile() || info.isSymLink()
        || info.suffix() != "ccstudio" || info.canonicalPath() != library().canonicalPath()
        || readProject(info.absoluteFilePath()).isEmpty() || !QFile::moveToTrash(info.absoluteFilePath())) {
        emit failed("Không chuyển được dự án vào Thùng rác.");
        return false;
    }
    if (current.value("file").toUrl() == file) current.clear();
    emit changed();
    return true;
}

QVariantList Projects::recent() const {
    QVariantList list;
    for (const auto &path : library().entryList({"*.ccstudio"}, QDir::Files, QDir::Time)) {
        auto item = readProject(library().filePath(path));
        if (!item.isEmpty()) list.append(item);
    }
    return list;
}

static QByteArray runTool(QString tool, QStringList args) {
    QProcess p;
#ifdef Q_OS_WIN
    const QString executable = root()+"/bin/ffmpeg/" + tool + ".exe";
#else
    const QString bundled = root()+"/bin/ffmpeg/" + tool;
    QString executable = QFileInfo::exists(bundled) ? bundled : QStandardPaths::findExecutable(tool);
    if (executable.isEmpty()) {
        const QString local = QDir::homePath()+"/.local/bin/"+tool;
        executable = QFileInfo::exists(local) ? local : tool;
    }
#endif
    p.start(executable, args);
    if (!p.waitForFinished(30000)) {
        p.kill();
        p.waitForFinished();
        return {};
    }
    return p.exitStatus() == QProcess::NormalExit && !p.exitCode() ? p.readAllStandardOutput() : QByteArray();
}

static QVariantMap inspectVideo(QVariantMap item) {
    QString path = item["video"].toString();
    QFileInfo source(path);
    if (!source.isFile() || path.startsWith("//") || !QDir::isAbsolutePath(path)) return {};
    auto info = QJsonDocument::fromJson(runTool("ffprobe", {"-v","error","-protocol_whitelist","file",
        "-select_streams","V:0","-show_entries","stream=width,height:stream_side_data=rotation:format=duration","-of","json",path})).object();
    auto stream = info["streams"].toArray().at(0).toObject();
    if (!stream["width"].toInt() || !library().mkpath(".")) return {};
    auto seconds = qRound64(info["format"].toObject()["duration"].toString().toDouble());
    item["duration"] = QString("%1:%2:%3").arg(seconds/3600,2,10,QChar('0'))
        .arg(seconds/60%60,2,10,QChar('0')).arg(seconds%60,2,10,QChar('0'));
    int width = stream["width"].toInt(), height = stream["height"].toInt();
    for (const auto &side : stream["side_data_list"].toArray()) {
        if (side.toObject()["rotation"].toInt() % 180) { std::swap(width,height); break; }
    }
    item["resolution"] = QString("%1 × %2").arg(width).arg(height);
    QByteArray key = path.toUtf8() + ':' + QByteArray::number(source.size()) + ':' + QByteArray::number(source.lastModified().toMSecsSinceEpoch());
    QString image = library().filePath(QCryptographicHash::hash(key,QCryptographicHash::Sha256).toHex() + ".jpg");
    if (!QFileInfo::exists(image)) {
        auto bytes = runTool("ffmpeg", {"-v","error","-nostdin","-protocol_whitelist","file","-i",path,
            "-map","0:V:0","-frames:v","1","-vf","scale=960:540:force_original_aspect_ratio=decrease",
            "-c:v","mjpeg","-f","image2pipe","pipe:1"});
        QSaveFile out(image);
        if (bytes.isEmpty() || !out.open(QIODevice::WriteOnly) || out.write(bytes)!=bytes.size() || !out.commit()) return {};
    }
    item["thumb"] = QUrl::fromLocalFile(image);
    item["sourceUrl"] = QUrl::fromLocalFile(path);
    return item;
}

void Projects::open(QUrl url) {
    if (pending) return;
    QString path = url.toLocalFile();
    QFileInfo file(path);
    if (!file.isFile()) return emit failed("Không tìm thấy tệp đã chọn.");
    QVariantMap item;
    if (file.fileName().compare("project.json",Qt::CaseInsensitive)==0) {
        const auto dir = file.absoluteDir();
        auto read = [](const QString &name) {
            QFile f(name);
            return f.open(QIODevice::ReadOnly) && f.size()<=16777216 ? f.readAll() : QByteArray{};
        };
        auto old = QJsonDocument::fromJson(read(path)).object();
        const auto source = dir.absoluteFilePath(old["input_video"].toString());
        if (!QFileInfo(source).isFile()) return emit failed("Không tìm thấy video gốc của dự án.");
        auto workspace = QJsonDocument::fromJson(read(dir.filePath("analysis/characters.json"))).object();
        item = {{"name",QFileInfo(source).completeBaseName()+" (Studio)"},{"video",source},{"workspace",workspace.toVariantMap()}};
        auto subtitles = read(dir.filePath("subtitle/subtitle.srt"));
        if (subtitles.isEmpty()) subtitles = read(dir.filePath("subtitle/original.srt"));
        const QRegularExpression stamp(R"((\d+):(\d+):(\d+)[,.](\d{3}))");
        QVariantList layers;
        const auto blocks = QString::fromUtf8(subtitles).replace("\r","").split("\n\n");
        for (const auto &block : blocks) {
            auto lines = block.trimmed().split('\n');
            if (lines.size()<3) continue;
            auto times = stamp.globalMatch(lines[1]);
            auto ms = [](QRegularExpressionMatch m) {
                return ((m.captured(1).toLongLong()*60+m.captured(2).toInt())*60+m.captured(3).toInt())*1000+m.captured(4).toInt();
            };
            if (!times.hasNext()) continue;
            auto begin = ms(times.next());
            if (!times.hasNext()) continue;
            auto end = ms(times.next());
            if (end<=begin) continue;
            layers.append(QVariantMap{{"kind",0},{"begin",begin},{"finish",end},{"caption",lines.mid(2).join("\n")},
                {"asset",""},{"px",0.1},{"py",0.75},{"pw",0.8},{"ph",0.18},{"size",5},{"strength",100},
                {"tint","#ffffff"},{"shown",true}});
        }
        item["layers"] = layers;
    } else if (file.suffix().compare("ccstudio",Qt::CaseInsensitive)==0) {
        item = readProject(path);
        if (item.isEmpty()) return emit failed("Dự án không hợp lệ hoặc khác phiên bản.");
    } else {
        item = {{"name", file.completeBaseName()}, {"video",file.absoluteFilePath()}};
    }
    pending = true;
    emit busyChanged();
    auto watcher = new QFutureWatcher<QVariantMap>(this);
    connect(watcher, &QFutureWatcher<QVariantMap>::finished, this, [this,watcher] {
        auto result = watcher->result();
        watcher->deleteLater();
        pending = false;
        emit busyChanged();
        if (result.isEmpty()) return emit failed("Không đọc được video. Kiểm tra tệp gốc, FFmpeg và quyền lưu ảnh.");
        if (!result.contains("file")) return create(result);
        current = result;
        emit opened(current);
    });
    watcher->setFuture(QtConcurrent::run(inspectVideo,item));
}

void Projects::copy(QString name) {
    if (pending || current.isEmpty() || name.trimmed().isEmpty()) return;
    auto item = current;
    item["name"] = name.trimmed();
    create(item);
}

void Projects::create(QVariantMap item) {
    QString path = library().filePath(QUuid::createUuid().toString(QUuid::WithoutBraces)+".ccstudio");
    item.remove("file");
    item.remove("date");
    auto source = item.take("sourceUrl");
    item["format"] = "capcap-studio-1";
    item["image"] = QFileInfo(item.take("thumb").toUrl().toLocalFile()).fileName();
    auto bytes = QJsonDocument::fromVariant(item).toJson();
    QSaveFile out(path);
    if (bytes.size()>maxProjectBytes || !out.open(QIODevice::WriteOnly) || out.write(bytes)!=bytes.size() || !out.commit())
        return emit failed("Không lưu được dự án.");
    current = readProject(path);
    current["sourceUrl"] = source;
    emit changed();
    emit opened(current);
}
