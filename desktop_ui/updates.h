#pragma once
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QRegularExpression>
#include <QSaveFile>
#include <QStandardPaths>
#include <QVersionNumber>

inline QString studioWorkspace() {
#ifdef STUDIO_PROTECTED
    return qEnvironmentVariable("VIETDUB_WORKSPACE", QCoreApplication::applicationDirPath());
#else
    return qEnvironmentVariable("VIETDUB_WORKSPACE", QDir::cleanPath(QString::fromUtf8(MEDIA_BIN)+"../.."));
#endif
}

inline QString studioUpdates() {
    return QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation)+"/StudioUpdates";
}

inline bool startInstalledBuild() {
    if (qEnvironmentVariableIsSet("VIETDUB_WORKSPACE") ||
        QCoreApplication::arguments().contains("--original")) return false;
    QFile file(studioUpdates()+"/current.json");
    if (!file.open(QIODevice::ReadOnly)) return false;
    const auto info = QJsonDocument::fromJson(file.readAll()).object();
    const auto name = info["build"].toString();
    const auto version = info["version"].toString();
    if (!QRegularExpression("^build-[a-zA-Z0-9_-]+$").match(name).hasMatch() ||
        QVersionNumber::fromString(version) <= QVersionNumber::fromString(QCoreApplication::applicationVersion())) return false;
    const auto folder = studioUpdates()+"/"+name;
    QProcess next;
    auto env = QProcessEnvironment::systemEnvironment();
    env.insert("VIETDUB_WORKSPACE",studioWorkspace());
    next.setProcessEnvironment(env);
    next.setWorkingDirectory(folder);
    next.setProgram(folder+"/"+QFileInfo(QCoreApplication::applicationFilePath()).fileName());
    next.setArguments(QCoreApplication::arguments().mid(1));
    return next.startDetached();
}
