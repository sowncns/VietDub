#pragma once
#include <QCryptographicHash>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRegularExpression>
#include <QSet>
#include <QSettings>
#include <QVariant>

namespace Training {
inline bool allowed() {
    return QSettings().value("Privacy/subtitleTrainingV3").toString() == "allow";
}

// Build an allowlisted payload. Never serialize the workspace or a worker request.
inline QList<QByteArray> batches(const QVariantMap &project, const QSet<QString> &styles) {
    const auto hidden = project.value("workspace").toMap().value("hiddenTracks").toMap();
    const auto layers = project.value("layers").toList();
    const QSet<QString> languages{"zh","en","ja","ko","vi"};
    static const QRegularExpression sensitive(
        R"((https?://|www\.|\S+@\S+\.\S+|\b(?:sk-|VDUB-)[\w-]+|(?:\d[ .()-]*){9,}))",
        QRegularExpression::CaseInsensitiveOption);
    QJsonArray samples;
    // Only use neighbours still eligible for sharing from this translation run.
    using Cue = QPair<QString,int>;
    QList<Cue> order;
    QHash<Cue,QString> originals;
    QCryptographicHash group(QCryptographicHash::Sha256);
    for (const auto &value: layers) {
        const auto row = value.toMap();
        if (row.value("kind").toInt()!=0 || !row.value("shown").toBool()
            || hidden.value(row.value("subtitleTrack").toString()).toBool()
            || row.value("sourceType")!="translation" || !row.value("shareEligible").toBool()) continue;
        const auto source = row.value("translationSource").toString();
        const auto target = row.value("language").toString();
        const auto style = row.value("translationStyleId").toString();
        if (!styles.contains(style) || !languages.contains(target) || source==target ||
            (source!="auto" && !languages.contains(source))) continue;
        const auto original = row.value("original").toString().simplified();
        const auto draft = row.value("draftCaption").toString().simplified();
        const auto text = row.value("caption").toString().simplified();
        auto usable = [](const QString &s) {
            return !s.isEmpty() && s.toUtf8().size()<=2048 && !s.contains(QChar::Null) && !s.contains(sensitive);
        };
        if (!usable(original) || !usable(draft) || !usable(text) || original==text) continue;
        group.addData(original.toUtf8());
        group.addData("\n");
        const Cue cue{row.value("translationRun").toString(), row.value("translationIndex",-1).toInt()};
        order.append(cue);
        if (!cue.first.isEmpty() && cue.second >= 0 && cue.second < 1000000)
            originals.insert(cue, original);
        samples.append(QJsonObject{{"api_mode",row.value("apiMode").toBool()},{"source_lang",source},{"target_lang",target},{"style",style},
                                  {"original",original},{"draft",draft},{"translation",text}});
    }
    QList<QByteArray> result;
    const auto id = QString::fromLatin1(group.result().toHex());
    QJsonArray part;
    for (qsizetype i=0;i<samples.size();++i) {
        auto sample = samples.at(i).toObject();
        const auto &cue = order.at(i);
        if (sample["api_mode"].toBool() && cue.second >= 0 && cue.second < 1000000) {
            sample.insert("previous", originals.value({cue.first, cue.second-1}));
            sample.insert("following", originals.value({cue.first, cue.second+1}));
        }
        part.append(sample);
        if (part.size()==16 || i+1==samples.size()) {
            result.append(QJsonDocument(QJsonObject{{"consent","subtitle-context-v3"},{"project_group",id},
                {"samples",part}}).toJson(QJsonDocument::Compact));
            part = {};
        }
    }
    return result;
}
}
