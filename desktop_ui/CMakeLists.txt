cmake_minimum_required(VERSION 3.21)
project(capcap_desktop_ui VERSION 1.0.0 LANGUAGES CXX)
find_program(RUSTC rustc REQUIRED)
if(WIN32)
    set(edit_object "${CMAKE_CURRENT_BINARY_DIR}/studio_edits.dll")
    set(rust_edit_args --target x86_64-pc-windows-gnu -C linker=gcc)
else()
    set(edit_object "${CMAKE_CURRENT_BINARY_DIR}/libstudio_edits.so")
    set(rust_edit_args)
endif()
add_custom_command(OUTPUT "${edit_object}"
    COMMAND "${RUSTC}" ${rust_edit_args} --crate-type cdylib -C panic=abort -C strip=symbols -O
        "${CMAKE_CURRENT_SOURCE_DIR}/timeline.rs" -o "${edit_object}"
    DEPENDS timeline.rs VERBATIM)
add_custom_target(build_edits DEPENDS "${edit_object}")
add_library(studio_edits SHARED IMPORTED)
set_target_properties(studio_edits PROPERTIES IMPORTED_IMPLIB "${edit_object}" IMPORTED_LOCATION "${edit_object}")
add_dependencies(studio_edits build_edits)

find_package(Qt6 6.5 REQUIRED COMPONENTS Quick Concurrent Multimedia Network)
# Qt 6.9+ ships QmlPrivate as its own package; 6.8 includes it in Qml.
if(Qt6_VERSION VERSION_GREATER_EQUAL 6.9)
    find_package(Qt6 6.5 REQUIRED COMPONENTS QmlPrivate)
endif()

qt_standard_project_setup(REQUIRES 6.5)
qt_add_executable(capcap_ui main.cpp projects.cpp projects.h)
set(VIETDUB_VERSION "${PROJECT_VERSION}" CACHE STRING "Studio release version")
set_target_properties(capcap_ui PROPERTIES BUILD_RPATH_USE_ORIGIN TRUE INSTALL_RPATH "$ORIGIN")
target_compile_definitions(capcap_ui PRIVATE STUDIO_VERSION="${VIETDUB_VERSION}")
option(STUDIO_PROTECTED "Load compiled worker modules and omit QML source" OFF)
if(STUDIO_PROTECTED)
    target_compile_definitions(capcap_ui PRIVATE STUDIO_PROTECTED)
    if(NOT MSVC)
        target_link_options(capcap_ui PRIVATE -s)
    endif()
else()
    target_compile_definitions(capcap_ui PRIVATE MEDIA_BIN="${CMAKE_CURRENT_SOURCE_DIR}/../bin/ffmpeg/")
endif()
set(ui_files
        qml/Main.qml
        qml/theme/Theme.qml
        qml/components/StudioButton.qml
        qml/components/StudioComboBox.qml
        qml/components/StudioField.qml
        qml/components/StudioTextArea.qml
        qml/components/StudioCheckBox.qml
        qml/components/StudioSpinBox.qml
        qml/components/StudioSlider.qml
        qml/components/SectionCard.qml
        qml/components/StudioDialog.qml
        qml/components/SettingsButton.qml
        qml/components/SettingsDialog.qml
        qml/components/Pipeline.qml
        qml/components/LogBox.qml
        qml/components/SubtitleMemory.qml
        qml/components/TranslationStyle.qml
        qml/components/ProjectHome.qml
        qml/components/ProjectBar.qml
        qml/components/ProButton.qml
        qml/components/ResourceButton.qml
        qml/components/ToolRail.qml
        qml/components/PreviewCanvas.qml
        qml/components/Inspector.qml
        qml/components/LayerPanel.qml
        qml/components/LayerCanvas.qml
        qml/components/ContextEditor.qml
        qml/components/LicenseDialog.qml
        qml/components/Jobs.qml
        qml/components/OcrAreaDialog.qml
        qml/components/ExportFolder.qml
        qml/components/Resources.qml
        qml/components/StartupSetup.qml
        qml/components/TrainingConsent.qml
        qml/components/ApiFields.qml
        qml/components/Timeline.qml
)
if(STUDIO_PROTECTED)
    set_source_files_properties(${ui_files} PROPERTIES QT_DISCARD_FILE_CONTENTS TRUE)
endif()
foreach(file IN LISTS ui_files)
    get_filename_component(name "${file}" NAME)
    set_source_files_properties("${file}" PROPERTIES QT_RESOURCE_ALIAS "${name}")
endforeach()
set_source_files_properties(qml/theme/Theme.qml PROPERTIES QT_QML_SINGLETON_TYPE TRUE)
set_source_files_properties(qml/components/vietdub.png PROPERTIES QT_RESOURCE_ALIAS "vietdub.png")
qt_add_qml_module(capcap_ui URI CapCap VERSION 1.0 QML_FILES ${ui_files} RESOURCES qml/components/vietdub.png)

if(WIN32)
    set_target_properties(capcap_ui PROPERTIES WIN32_EXECUTABLE TRUE)
endif()
target_link_libraries(capcap_ui PRIVATE Qt6::Quick Qt6::Network Qt6::Concurrent Qt6::Multimedia studio_edits)
add_executable(check_projects EXCLUDE_FROM_ALL check_projects.cpp projects.cpp projects.h)
target_compile_definitions(check_projects PRIVATE PROJECT_TEST MEDIA_BIN="${CMAKE_CURRENT_SOURCE_DIR}/../bin/ffmpeg/")
target_link_libraries(check_projects PRIVATE Qt6::Gui Qt6::Network Qt6::Concurrent studio_edits)

