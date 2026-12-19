import QtQuick
import QtCore
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

StudioDialog {
    id: settingsDialog
    objectName: "settingsDialog"
    required property var host
    anchors.centerIn: parent
    width: Math.min(620, host.width - 56)
    title: "Cài đặt hệ thống"
    modal: true
    focus: true

    Settings {
        id: perf
        category: "Performance"
        property int mode: 0
        property int ram: 4
        property int vram: 4
        property int threads: 4
        property int cache: 1024
    }

    onOpened: {
        if (host.store && !host.resources.deviceMode && !host.resources.loading && !host.resources.running && !host.jobs.running) {
            host.resources.refresh()
        }
    }

    contentItem: ColumnLayout {
        spacing: 12

        SectionCard {
            title: "Hiệu năng & Bộ nhớ"
            subtitle: "Áp dụng cho tác vụ OCR, STT, dịch và xuất video tiếp theo."

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Label { text: "Chế độ vận hành"; Layout.preferredWidth: 136; color: Theme.textSecondary }
                StudioComboBox {
                    objectName: "performanceMode"
                    Layout.fillWidth: true
                    model: ["Tự động", "Tiết kiệm RAM", "Cân bằng", "Hiệu năng cao", "Tùy chỉnh"]
                    currentIndex: perf.mode
                    onActivated: { perf.mode = currentIndex; perf.sync() }
                }
            }

            GridLayout {
                visible: perf.mode === 4
                Layout.fillWidth: true
                columns: 3
                columnSpacing: 10
                rowSpacing: 6

                Label { text: "Mục tiêu RAM (GiB)"; color: Theme.muted; font.pixelSize: 12 }
                Label { text: "VRAM (GiB)"; color: Theme.muted; font.pixelSize: 12 }
                Label { text: "Luồng AI"; color: Theme.muted; font.pixelSize: 12 }

                StudioSpinBox {
                    Layout.fillWidth: true
                    from: 1; to: 256
                    value: perf.ram
                    onValueModified: { perf.ram = value; perf.sync() }
                }
                StudioSpinBox {
                    Layout.fillWidth: true
                    from: 1; to: 128
                    value: perf.vram
                    onValueModified: { perf.vram = value; perf.sync() }
                }
                StudioSpinBox {
                    Layout.fillWidth: true
                    from: 1; to: 32
                    value: perf.threads
                    onValueModified: { perf.threads = value; perf.sync() }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Label { text: "Bộ đệm OCR/STT (MiB)"; Layout.preferredWidth: 136; color: Theme.textSecondary }
                StudioSpinBox {
                    Layout.preferredWidth: 160
                    from: 64; to: 32768; stepSize: 64
                    value: perf.cache
                    onValueModified: { perf.cache = value; perf.sync() }
                }
                Label {
                    Layout.fillWidth: true
                    text: "Tự dọn kết quả cũ khi vượt hạn mức"
                    color: Theme.muted
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }
            }
        }

        SectionCard {
            title: "Thiết bị xử lý AI"
            subtitle: settingsDialog.host.resources.loading
                ? "Đang kiểm tra phần cứng…"
                : (settingsDialog.host.resources.gpuReason || "CUDA sẵn sàng. Chọn thiết bị chạy nhận dạng và giọng đọc.")

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Repeater {
                    model: ["CPU", "GPU"]
                    delegate: StudioButton {
                        required property string modelData
                        text: modelData === "GPU" ? "GPU (CUDA)" : "CPU"
                        checked: settingsDialog.host.resources.deviceMode === modelData
                        enabled: !!settingsDialog.host.resources.deviceMode
                                 && !settingsDialog.host.resources.loading
                                 && !settingsDialog.host.resources.running
                                 && (modelData === "CPU" || !settingsDialog.host.resources.gpuReason)
                        onClicked: if (!checked) settingsDialog.host.resources.refresh(modelData === "CPU" ? "cpu" : "cuda")
                    }
                }
                Item { Layout.fillWidth: true }
                StudioButton {
                    text: "Quản lý model AI…"
                    onClicked: {
                        settingsDialog.close()
                        settingsDialog.host.openResources()
                    }
                }
            }
        }

        SectionCard {
            title: "Dữ liệu học tập & Quyền riêng tư"

            RowLayout {
                Layout.fillWidth: true
                spacing: 16
                StudioCheckBox {
                    text: "Ghi nhớ sửa lỗi OCR"
                    checked: settingsDialog.host.memory.ocrEnabled
                    onClicked: settingsDialog.host.memory.ocrEnabled = checked
                }
                StudioCheckBox {
                    text: "Ghi nhớ bản dịch AI"
                    checked: settingsDialog.host.memory.translationEnabled
                    onClicked: settingsDialog.host.memory.translationEnabled = checked
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                StudioButton {
                    text: "Mở bộ nhớ phụ đề…"
                    onClicked: {
                        settingsDialog.close()
                        settingsDialog.host.memory.open()
                    }
                }
                StudioButton {
                    objectName: "privacySettings"
                    text: "Quyền riêng tư · " + (settingsDialog.host.trainingConsent.sharingAllowed ? "Cho phép chia sẻ" : "Không chia sẻ")
                    onClicked: settingsDialog.host.trainingConsent.open()
                }
                Item { Layout.fillWidth: true }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            StudioButton {
                flat: true
                text: "Giấy phép & Cập nhật…"
                onClicked: {
                    settingsDialog.close()
                    settingsDialog.host.license.show()
                }
            }
            Item { Layout.fillWidth: true }
            StudioButton {
                text: "Đóng"
                highlighted: true
                onClicked: settingsDialog.close()
            }
        }
    }
}
