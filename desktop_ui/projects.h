#pragma once
#include <QObject>
#include <QVariant>
#include <QUrl>
#include <QProcess>
#include <QTemporaryDir>
#include <QSharedPointer>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QPointer>

class Projects : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList translationPresets READ translationPresets CONSTANT)
    Q_PROPERTY(QVariantList recent READ recent NOTIFY changed)
    Q_PROPERTY(QVariantMap catalog MEMBER catalog NOTIFY catalogChanged)
    Q_PROPERTY(QVariantMap devices MEMBER devices NOTIFY catalogChanged)
    Q_PROPERTY(bool busy MEMBER pending NOTIFY busyChanged)
public:
    QVariantList translationPresets() const;
    QVariantList recent() const;
    Q_INVOKABLE void refreshVoices();
    void checkUpdate();
    Q_SIGNAL void updateAvailable(QVariantMap info);
    Q_INVOKABLE void open(QUrl url);
    Q_INVOKABLE bool trashProject(QUrl file);
    Q_INVOKABLE void copy(QString name);
    Q_INVOKABLE QVariantMap readMemory() const;
    Q_INVOKABLE bool updateMemory(QVariantList changes);
    Q_INVOKABLE bool saveLayers(QVariantList layers);
    Q_INVOKABLE bool saveDubEdit(QVariantList layers, QVariantMap workspace);
    Q_INVOKABLE bool saveContext(QVariantMap workspace);
    Q_INVOKABLE void run(QString task, QVariantMap options, QUrl input);
    Q_INVOKABLE void cancel();
    Q_INVOKABLE void finishPipeline() { if (!worker) pipelineDir.reset(); }
    Q_INVOKABLE void stopSharing();
    Q_INVOKABLE void apiKeyAction(int requestId, QVariantMap options);
    Q_SIGNAL void apiKeyFinished(int requestId, bool ok, bool saved);
    Q_SIGNAL void sharingStatus(QString message);
    Q_INVOKABLE QUrl localFileUrl(const QString &path) const { return QUrl::fromLocalFile(path); }
    Q_INVOKABLE void reveal(QUrl file);
    Q_INVOKABLE QStringList voices() const;
    Q_INVOKABLE QVariantList edit(QVariantList rows, int limit, int op, int index, int value);
signals:
    void catalogChanged();
    void changed();
    void busyChanged();
    void opened(QVariantMap project);
    void failed(QString message);
    void completed(QVariantMap result);
    void metrics(QString message);
    void progress(QString message);
    void resourceProgress(QVariantMap progress);
private:
    QNetworkAccessManager trainingNetwork;
    QPointer<QNetworkReply> upload;
    QList<QByteArray> uploadQueue;
    quint64 sharingRevision = 0;
    void sendNextBatch();
    QVariantMap catalog, devices;
    bool pending = false;
    QProcess *worker = nullptr;
    QSharedPointer<QTemporaryDir> pipelineDir;
    QString pipelineRun;
    QVariantMap current;
    void create(QVariantMap project);
    bool updateFields(const QVariantMap &fields);
    bool updateField(QString key, const QVariant &result);
};
