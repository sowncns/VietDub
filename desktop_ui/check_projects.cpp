#include "projects.h"
#include "training.h"
#include <QCoreApplication>
#include <QTemporaryDir>
#include <QDir>
#include <QImage>
#include <QTimer>

int main(int argc, char **argv) {
    QCoreApplication app(argc,argv);
    if (argc != 2 && argc != 3) return 2;
    auto video = QFileInfo(app.arguments().at(1)).absoluteFilePath();
    auto legacy = argc==3 ? QFileInfo(app.arguments().at(2)).absoluteFilePath() : QString();
    auto previous = QDir::currentPath();
    QTemporaryDir tmp;
    if (!tmp.isValid() || !QDir::setCurrent(tmp.path())) return 3;
    QCoreApplication::setOrganizationName("VietDubTests");
    QCoreApplication::setApplicationName("Training");
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,tmp.path());
    if (Training::allowed()) return 24;
    QSettings().setValue("Privacy/subtitleTrainingV3","allow");
    if (!Training::allowed()) return 25;
    QSettings().setValue("Privacy/subtitleTrainingV3","decline");
    if (Training::allowed()) return 26;
    QVariantMap row{{"kind",0},{"shown",true},{"subtitleTrack",4},{"sourceType","translation"},
        {"translationStyleId","zh_wuxia_xianxia"},{"translationSource","zh"},{"language","vi"},
        {"original","师父"},{"draftCaption","Thầy"},{"caption","Sư phụ"},{"shareEligible",true}};
    QVariantMap project{{"workspace",QVariantMap{{"translationPreset","general_default"},{"translationStyle","private instructions"}}},
        {"layers",QVariantList{row}},{"video","private.mp4"}};
    const QSet<QString> styles{"zh_wuxia_xianxia","general_default"};
    auto payload = Training::batches(project,styles);
    if (payload.size()!=1 || payload[0].contains("private")) return 27;
    auto sample = QJsonDocument::fromJson(payload.first()).object()["samples"].toArray().first().toObject();
    if (sample["style"]!="zh_wuxia_xianxia" || sample["draft"]!="Thầy" || sample["translation"]!="Sư phụ") return 28;
    for (auto field: {"shareEligible","shown","draftCaption","translationStyleId"}) {
        auto invalid = row;
        invalid.remove(field);
        project["layers"] = QVariantList{invalid};
        if (!Training::batches(project,styles).isEmpty()) return 29;
    }
    row["translationRun"]="local-only";
    row["translationIndex"]=1;
    row["apiMode"]=true;
    auto prev=row, next=row;
    prev["translationIndex"]=0;
    prev["original"]="你好";
    next["translationIndex"]=2;
    next["shown"]=false;
    project["layers"]=QVariantList{row, next, prev};
    const auto batch=Training::batches(project,styles).first();
    const auto api=QJsonDocument::fromJson(batch).object()["samples"].toArray().first().toObject();
    if (api["previous"]!="你好" || api["following"]!="" || batch.contains("local-only")) return 31;
    Projects store;
    if (store.translationPresets().size()<11) return 22;
    const QString key = "zh:你好/世界";
    auto editMemory = [&](QString before, QString after) {
        return store.updateMemory({QVariantMap{{"key",key},{"before",before},{"after",after}}});
    };
    if (!editMemory("","Chào bạn") ||
        Projects().readMemory().value(key) != "Chào bạn" ||
        editMemory("","stale") ||
        !editMemory("Chào bạn","") ||
        !store.readMemory().isEmpty()) return 20;
    int step = 0;
    QUrl original;
    QByteArray bytes;
    QObject::connect(&store,&Projects::failed,[](QString message){
        qCritical() << message;
        QCoreApplication::exit(4);
    });
    QObject::connect(&store,&Projects::opened,[&](QVariantMap data){
        qInfo() << data["name"] << data["resolution"] << data["duration"];
        if (step==3 && !legacy.isEmpty()) {
            app.exit(data["layers"].toList().isEmpty() || data["file"].toUrl().toLocalFile()==legacy ? 19 : 0);
            return;
        }
        if (QImage(data["thumb"].toUrl().toLocalFile()).isNull() || data["video"] != video
            || data["sourceUrl"].toUrl().toLocalFile() != video)
            return app.exit(5);
        if (++step == 1) {
            original = data["file"].toUrl();
            QFile file(original.toLocalFile());
            if (!file.open(QIODevice::ReadOnly)) return app.exit(6);
            bytes = file.readAll();
            store.copy("Bản sao");
        } else if (step == 2) {
            if (store.recent().size()!=2 || original==data["file"].toUrl()) return app.exit(7);
            QVariantList rows{QVariantMap{{"start",0},{"end",6000}}};
            rows = store.edit(rows,6000,1,0,2000);
            if (rows.size()!=2) return app.exit(10);
            rows = store.edit(rows,6000,3,1,0);
            if (rows.size()!=2 || rows.first().toMap()["start"].toInt()!=2000) return app.exit(11);
            if (!store.saveLayers({QVariantMap{{"kind",0},{"caption","Chào Việt Nam"},{"px",0.34},{"shown",true},{"begin",0},{"finish",1500}}})) return app.exit(13);
            if (!store.saveContext({{"context","Ngữ cảnh thử"}})) return app.exit(15);
            store.open(data["file"].toUrl());
        } else {
            auto rows = data["clips"].toList();
            auto layers = data["layers"].toList();
            if (data["workspace"].toMap()["context"]!="Ngữ cảnh thử") return app.exit(16);
            if (layers.size()!=1 || layers.first().toMap()["caption"]!="Chào Việt Nam"
                || layers.first().toMap()["px"].toDouble()!=0.34) return app.exit(14);
            if (rows.size()!=2 || rows.first().toMap()["start"].toInt()!=2000
                || rows.last().toMap()["end"].toInt()!=2000) return app.exit(12);
            QFile file(original.toLocalFile());
            if (!file.open(QIODevice::ReadOnly) || file.readAll()!=bytes || data["name"]!="Bản sao") return app.exit(8);
            QFile srt("test.srt");
            if (!srt.open(QIODevice::WriteOnly)) return app.exit(17);
            srt.write("1\n00:00:00,100 --> 00:00:01,300\nHello\n");
            srt.close();
            store.run("import",{},QUrl::fromLocalFile(QFileInfo(srt).absoluteFilePath()));
        }
    });
    QObject::connect(&store,&Projects::completed,[&](QVariantMap result){
        fprintf(stderr,"%s\n",qPrintable(result["error"].toString()));
        const auto cues = result["cues"].toList();
        if (cues.size()!=1 || cues.first().toMap()["text"]!="Hello") return app.exit(18);
        if (!store.trashProject(original) || QFileInfo::exists(original.toLocalFile()) ||
            !QFileInfo::exists(video) || store.recent().size() != 1) return app.exit(21);
        if (legacy.isEmpty()) app.exit(0);
        else store.open(QUrl::fromLocalFile(legacy));
    });
    QTimer::singleShot(0,[&]{ store.open(QUrl::fromLocalFile(video)); });
    QTimer::singleShot(70000,[]{ QCoreApplication::exit(9); });
    int result = app.exec();
    QDir::setCurrent(previous);
    return result;
}
