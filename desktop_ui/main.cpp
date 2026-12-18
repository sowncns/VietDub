#include <QIcon>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include "projects.h"
#include "updates.h"
#include <QTimer>

int main(int argc, char *argv[]) {
    QGuiApplication app(argc, argv);
    app.setApplicationName("CapCap");
    app.setOrganizationName("CapCap");
    app.setApplicationDisplayName("VietDub Studio");
    app.setApplicationVersion(STUDIO_VERSION);
    app.setWindowIcon(QIcon(":/qt/qml/CapCap/vietdub.png"));

    qputenv("QT_QUICK_CONTROLS_STYLE", "Basic");
    if (startInstalledBuild()) return 0;
    const auto expected = qEnvironmentVariable("VIETDUB_EXPECTED");
    qunsetenv("VIETDUB_EXPECTED");
    if (!expected.isEmpty() && expected != app.applicationVersion()) return 2;
    Projects projects;
    projects.refreshVoices();
    QQmlApplicationEngine engine;
    engine.rootContext()->setContextProperty("projectStore", &projects);
    engine.loadFromModule("CapCap", "Main");
    if (engine.rootObjects().isEmpty()) return 1;
    projects.checkUpdate();
    if (!expected.isEmpty()) {
        QTimer::singleShot(1500, &app, [expected] {
            QSaveFile marker(QCoreApplication::applicationDirPath()+"/.ready");
            if (marker.open(QIODevice::WriteOnly)) {
                marker.write(expected.toUtf8());
                marker.commit();
            }
        });
    }
    return app.exec();
}

